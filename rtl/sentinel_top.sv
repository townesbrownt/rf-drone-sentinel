// Townes Brown-Tomas
// The whole instrument: ADC samples in, VGA picture and drone alert out. No processor.

module sentinel_top #(
  parameter     MEM_DIR = "mem",
  parameter int CE_DIV  = 4              // clk / pixel clock: 4 for 100 MHz and 640x480
) (
  input  logic        clk,
  input  logic        rst,
  input  logic        s_axis_tvalid,
  output logic        s_axis_tready,
  input  logic [23:0] s_axis_tdata,      // {Q[11:0], I[11:0]}
  output logic        vga_hsync,
  output logic        vga_vsync,
  output logic        vga_de,
  output logic [11:0] vga_rgb,
  output logic        alert,
  output logic        fault              // sticky: a hardware limit was exceeded
);

  logic        cell_valid, cell_last, burst_valid, burst_drone, slots_full, overrun, fifo_full;
  logic [7:0]  cell_k, burst_lo, burst_hi;
  logic [3:0]  cell_level;
  logic [31:0] burst_start;
  logic [10:0] burst_len;

  drone_detector #(.MEM_DIR(MEM_DIR)) u_detector (
    .clk, .rst, .s_axis_tvalid, .s_axis_tready, .s_axis_tdata,
    .burst_valid, .burst_start, .burst_len, .burst_lo, .burst_hi,
    /* verilator lint_off PINCONNECTEMPTY */ .burst_mode(), /* verilator lint_on PINCONNECTEMPTY */
    .burst_drone, .alert,
    .cell_valid, .cell_k, .cell_level, .cell_last, .slots_full, .overrun, .fifo_full
  );

  waterfall_vga #(.MEM_DIR(MEM_DIR), .CE_DIV(CE_DIV)) u_screen (
    .clk, .rst, .cell_valid, .cell_k, .cell_level, .cell_last,
    .burst_valid, .burst_drone, .burst_start, .burst_len, .burst_lo, .burst_hi, .alert,
    .vga_hsync, .vga_vsync, .vga_de, .vga_rgb
  );

  assign fault = slots_full | overrun | fifo_full;

endmodule
