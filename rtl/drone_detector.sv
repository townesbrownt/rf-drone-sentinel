// Townes Brown-Tomas
// Receive-only drone-link detector on one chip: 32 MS/s of 902-928 MHz in, drone alert out.
//
//   ADC samples -> pfb_channelizer -> cell_power -> cfar_median -> burst_extract
//               -> clock_tracker -> one record per burst, and an alert
//
// Bit-exact with channelize_fx() followed by detect_fx() in src/sentinel.
// Needs at least one clock per sample. The status flags are sticky and stay 0 unless
// traffic exceeds what the model also drops (slots_full) or the hardware limits.

module drone_detector #(
  parameter MEM_DIR = "mem"
) (
  input  logic        clk,
  input  logic        rst,
  input  logic        s_axis_tvalid,
  output logic        s_axis_tready,
  input  logic [23:0] s_axis_tdata,    // {Q[11:0], I[11:0]}
  output logic        burst_valid,
  output logic [31:0] burst_start,     // in 64 us frames
  output logic [10:0] burst_len,
  output logic [7:0]  burst_lo,        // channels, 0 = 899 MHz, 125 kHz steps
  output logic [7:0]  burst_hi,
  output logic [2:0]  burst_mode,
  output logic        burst_drone,
  output logic        alert,
  output logic        cell_valid,      // spectrum cells for a display, in channel order
  output logic [7:0]  cell_k,
  output logic [3:0]  cell_level,
  output logic        cell_last,
  output logic        slots_full,
  output logic        overrun,
  output logic        fifo_full
);

  logic        ch_v, ch_last;
  logic [35:0] ch_d;
  logic [7:0]  ch_k;
  pfb_channelizer #(.MEM_DIR(MEM_DIR)) u_channelizer (
    .clk, .rst, .s_axis_tvalid, .s_axis_tready, .s_axis_tdata,
    .m_axis_tvalid(ch_v), .m_axis_tdata(ch_d), .m_axis_tuser(ch_k), .m_axis_tlast(ch_last)
  );

  logic        pw_v, pw_last;
  logic [14:0] pw_code;
  logic [7:0]  pw_k;
  cell_power u_power (
    .clk, .rst, .in_valid(ch_v), .in_data(ch_d), .in_k(ch_k), .in_last(ch_last),
    .out_valid(pw_v), .out_code(pw_code), .out_k(pw_k), .out_last(pw_last)
  );

  logic               cf_v, cf_grow, cf_seed, cf_last;
  logic [7:0]         cf_k;
  logic signed [39:0] cf_ex;
  cfar_median u_cfar (
    .clk, .rst, .in_valid(pw_v), .in_code(pw_code), .in_k(pw_k), .in_last(pw_last),
    .out_valid(cf_v), .out_k(cf_k), .out_grow(cf_grow), .out_seed(cf_seed), .out_excess(cf_ex), .out_level(cell_level), .out_last(cf_last)
  );
  assign cell_valid = cf_v;
  assign cell_k     = cf_k;
  assign cell_last  = cf_last;

  logic        ex_v;
  logic [31:0] ex_start, ex_closed;
  logic [10:0] ex_len;
  logic [7:0]  ex_lo, ex_hi;
  burst_extract u_extract (
    .clk, .rst, .in_valid(cf_v), .in_k(cf_k), .in_grow(cf_grow), .in_seed(cf_seed), .in_excess(cf_ex), .in_last(cf_last),
    .out_valid(ex_v), .out_start(ex_start), .out_len(ex_len), .out_lo(ex_lo), .out_hi(ex_hi), .out_closed(ex_closed),
    .slots_full, .overrun
  );

  clock_tracker #(.MEM_DIR(MEM_DIR)) u_tracker (
    .clk, .rst, .in_valid(ex_v), .in_start(ex_start), .in_len(ex_len), .in_lo(ex_lo), .in_hi(ex_hi), .in_closed(ex_closed),
    .out_valid(burst_valid), .out_start(burst_start), .out_len(burst_len), .out_lo(burst_lo), .out_hi(burst_hi),
    .out_mode(burst_mode), .out_drone(burst_drone), .alert, .fifo_full
  );

endmodule
