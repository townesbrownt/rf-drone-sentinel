// Townes Brown-Tomas
// 256-channel critically sampled polyphase channelizer, the FPGA front end of
// rf-drone-sentinel. 32 MS/s complex in, 256 channels of 125 kHz out.
// Bit-exact with channelize_fx() in src/sentinel/fixed.py (default FxConfig).
//
//   s_axis: one complex ADC sample per beat, tdata = {Q[11:0], I[11:0]}
//   m_axis: one channel sample per beat, tdata = {Q[17:0], I[17:0]},
//           tuser = channel index k (0 = DC, natural FFT order), tlast at k = 255
//
// shortcut: no back-pressure (s_axis_tready is always 1, m_axis has no tready);
// fine while the consumer (CFAR) accepts every beat, add a skid buffer if not.

module pfb_channelizer #(
  parameter MEM_DIR = "mem"
) (
  input  logic        clk,
  input  logic        rst,
  input  logic        s_axis_tvalid,
  output logic        s_axis_tready,
  input  logic [23:0] s_axis_tdata,
  output logic        m_axis_tvalid,
  output logic [35:0] m_axis_tdata,
  output logic [7:0]  m_axis_tuser,
  output logic        m_axis_tlast
);

  localparam int N = 256, W = 18;

  assign s_axis_tready = 1'b1;

  // Polyphase FIR
  logic                fir_v;
  logic signed [W-1:0] fir_i, fir_q;

  pfb_fir #(.MEM_DIR(MEM_DIR)) u_fir (
    .clk, .rst,
    .in_valid(s_axis_tvalid), .in_i(s_axis_tdata[11:0]), .in_q(s_axis_tdata[23:12]),
    .out_valid(fir_v), .out_i(fir_i), .out_q(fir_q)
  );

  // 8 FFT stages, L = 128, 64, ..., 1
  logic                v  [9];
  logic signed [W-1:0] re [9], im [9];
  assign v[0] = fir_v; assign re[0] = fir_i; assign im[0] = fir_q;

  genvar s;
  generate
    for (s = 0; s < 8; s++) begin : g_fft
      r2sdf_stage #(.L(N >> (s + 1)), .N(N), .W(W), .MEM_DIR(MEM_DIR)) u_stage (
        .clk, .rst,
        .in_valid(v[s]),      .in_re(re[s]),      .in_im(im[s]),
        .out_valid(v[s + 1]), .out_re(re[s + 1]), .out_im(im[s + 1])
      );
    end
  endgenerate

  // Natural order out
  logic signed [W-1:0] o_re, o_im;
  bitrev_reorder #(.N(N), .W(W)) u_reorder (
    .clk, .rst,
    .in_valid(v[8]), .in_re(re[8]), .in_im(im[8]),
    .out_valid(m_axis_tvalid), .out_re(o_re), .out_im(o_im),
    .out_k(m_axis_tuser), .out_last(m_axis_tlast)
  );
  assign m_axis_tdata = {o_im, o_re};

endmodule
