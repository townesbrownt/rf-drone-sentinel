// Townes Brown-Tomas
// One stage of a streaming radix-2 decimation-in-frequency FFT (R2SDF:
// single-path delay feedback). The stage works on groups of 2L samples:
//
//   first half  (j = 0..L-1): park x[j] in the feedback FIFO, and send out the
//                             difference d[j] saved from the previous group,
//                             times the twiddle W^(j*STRIDE)
//   second half (j = 0..L-1): butterfly of FIFO head a = x[j] with input b:
//                             send out (a + b) / 2, park d[j] = a - b
//
// So each group comes out as L sums then L twiddled differences, one group
// late. That is exactly one stage of fft_dif() in src/sentinel/fixed.py:
//   a' = round((a + b) / 2),  b' = round((a - b) * W / 2^TW_W),  saturated.
// W = 1 and W = -j are applied exactly (pass-through, swap/negate): the ROM
// cannot hold +1.0, and the model does the same.
//
// Pipeline: s1 FIFO/butterfly, s2 multiply, s3 add + round + saturate.
// The first L outputs after reset would be differences of a group that never
// existed, so they are not marked valid.

module r2sdf_stage #(
  parameter int L      = 128,      // half the group size: 128, 64, ..., 1
  parameter int N      = 256,      // FFT size (sets the twiddle stride)
  parameter int W      = 18,       // data width in and out
  parameter int TW_W   = 18,       // twiddle width
  parameter     MEM_DIR = "mem"    // holds tw_re.hex, tw_im.hex (W^k, k = 0..N/2-1)
) (
  input  logic                clk,
  input  logic                rst,
  input  logic                in_valid,
  input  logic signed [W-1:0] in_re,
  input  logic signed [W-1:0] in_im,
  output logic                out_valid,
  output logic signed [W-1:0] out_re,
  output logic signed [W-1:0] out_im
);

  localparam int  LW     = (L > 1) ? $clog2(L) : 1;
  localparam int  STRIDE = N / (2 * L);          // twiddle index step for this stage
  localparam int  DW     = W + 1;                // a +/- b needs one more bit
  localparam int  KW     = $clog2(N / 2);
  localparam int  PW     = DW + TW_W;            // one product
  localparam bit  MULT   = (L > 2);              // L = 2 and 1 only ever use W = 1 or -j

  // ---------------------------------------------------------------------------
  // Group position and feedback FIFO (L entries of {re, im}, DW bits each)
  // ---------------------------------------------------------------------------
  logic          second;   // in the second half of the group
  logic [LW-1:0] j;        // position within the half
  logic          primed;   // a full first half has passed since reset

  always_ff @(posedge clk) begin
    if (rst) begin
      j <= '0; second <= 1'b0; primed <= 1'b0;
    end else if (in_valid) begin
      if (L == 1 || j == LW'(L - 1)) begin
        j <= '0;
        second <= ~second;
        primed <= 1'b1;
      end else begin
        j <= j + 1'b1;
      end
    end
  end

  logic signed [DW-1:0] fifo_re [L], fifo_im [L];
  initial for (int a = 0; a < L; a++) begin fifo_re[a] = '0; fifo_im[a] = '0; end

  wire  signed [DW-1:0] head_re = fifo_re[j];
  wire  signed [DW-1:0] head_im = fifo_im[j];
  wire  signed [DW-1:0] x_re    = DW'(in_re);
  wire  signed [DW-1:0] x_im    = DW'(in_im);

  // ---------------------------------------------------------------------------
  // s1: butterfly or pass the parked difference; park the new value
  // ---------------------------------------------------------------------------
  logic                 v1, is_sum1;
  logic signed [DW-1:0] re1, im1;
  logic [KW-1:0]        k1;

  always_ff @(posedge clk) begin
    if (rst) v1 <= 1'b0;
    else     v1 <= in_valid && (primed || second);
    if (in_valid) begin
      if (second) begin
        fifo_re[j] <= head_re - x_re;
        fifo_im[j] <= head_im - x_im;
        re1 <= head_re + x_re;
        im1 <= head_im + x_im;
      end else begin
        fifo_re[j] <= x_re;
        fifo_im[j] <= x_im;
        re1 <= head_re;
        im1 <= head_im;
      end
      is_sum1 <= second;
      k1      <= KW'(j * STRIDE);
    end
  end

  // ---------------------------------------------------------------------------
  // Twiddle ROM
  // ---------------------------------------------------------------------------
  logic signed [TW_W-1:0] tw_re [N/2], tw_im [N/2];
  initial begin
    $readmemh({MEM_DIR, "/tw_re.hex"}, tw_re);
    $readmemh({MEM_DIR, "/tw_im.hex"}, tw_im);
  end

  // ---------------------------------------------------------------------------
  // s2: complex multiply (four products), or set up an exact path
  //   kind 0: sum           -> value / 2
  //   kind 1: W = 1         -> value / 2
  //   kind 2: W = -j        -> (im, -re) / 2
  //   kind 3: general W     -> products / 2^TW_W
  // ---------------------------------------------------------------------------
  logic                 v2;
  logic [1:0]           kind2;
  logic signed [DW:0]   ex_re2, ex_im2;          // exact paths, one spare bit for -re
  logic signed [PW-1:0] p_rr, p_ii, p_ri, p_ir;

  always_ff @(posedge clk) begin
    if (rst) v2 <= 1'b0;
    else     v2 <= v1;
    if (is_sum1 || k1 == '0) begin
      kind2  <= is_sum1 ? 2'd0 : 2'd1;
      ex_re2 <= (DW + 1)'(re1);
      ex_im2 <= (DW + 1)'(im1);
    end else if (k1 == KW'(N / 4)) begin
      kind2  <= 2'd2;
      ex_re2 <= (DW + 1)'(im1);
      ex_im2 <= -(DW + 1)'(re1);
    end else begin
      kind2  <= 2'd3;
    end
    if (MULT) begin
      p_rr <= re1 * tw_re[k1];
      p_ii <= im1 * tw_im[k1];
      p_ri <= re1 * tw_im[k1];
      p_ir <= im1 * tw_re[k1];
    end else begin
      p_rr <= '0; p_ii <= '0; p_ri <= '0; p_ir <= '0;
    end
  end

  // ---------------------------------------------------------------------------
  // s3: add products, round, saturate, output
  // ---------------------------------------------------------------------------
  logic signed [PW:0]  m_re, m_im;
  logic signed [W-1:0] ex_re_r, ex_im_r, m_re_r, m_im_r;

  assign m_re = (PW + 1)'(p_rr) - (PW + 1)'(p_ii);
  assign m_im = (PW + 1)'(p_ri) + (PW + 1)'(p_ir);

  round_sat #(.IW(DW + 1), .S(1),    .OW(W)) u_ex_re (.x(ex_re2), .y(ex_re_r));
  round_sat #(.IW(DW + 1), .S(1),    .OW(W)) u_ex_im (.x(ex_im2), .y(ex_im_r));
  round_sat #(.IW(PW + 1), .S(TW_W), .OW(W)) u_m_re  (.x(m_re),   .y(m_re_r));
  round_sat #(.IW(PW + 1), .S(TW_W), .OW(W)) u_m_im  (.x(m_im),   .y(m_im_r));

  always_ff @(posedge clk) begin
    if (rst) out_valid <= 1'b0;
    else     out_valid <= v2;
    out_re <= (kind2 == 2'd3) ? m_re_r : ex_re_r;
    out_im <= (kind2 == 2'd3) ? m_im_r : ex_im_r;
  end

endmodule
