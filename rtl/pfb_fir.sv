// Townes Brown-Tomas
// Polyphase FIR half of the channelizer. One complex sample in per valid.
//
// The input arrives in blocks of M = 256 samples; m is the position in the
// block. Output frame n, position m is
//     sum over p = 0..7 of  x[block n+p][m] * h[p][m]
// so each branch m needs the same position from the last 7 blocks. Those live
// in 7 history RAMs (one per tap, 256 deep). Every new sample reads all 7 at
// address m, and the RAMs shift by one block: hist[p][m] <= hist[p+1][m],
// hist[6][m] <= new sample.
//
// Pipeline (valid travels with the data, so input gaps are fine):
//   s1: register sample, read history + coefficient ROMs at address m
//   s2: 16 multiplies (8 taps x I/Q), write the shifted history back
//   s3: sum the 8 products in two registered levels (pairs, then the 4 pairs)
//   s4: round and saturate to OUT_W, output
// Nothing comes out until 7 full blocks of history exist, matching the
// Python model (frame 0 = blocks 0..7).

module pfb_fir #(
  parameter int M      = 256,
  parameter int TAPS   = 8,
  parameter int IN_W   = 12,
  parameter int COEF_W = 18,
  parameter int OUT_W  = 18,
  parameter int SHIFT  = 12,       // from sentinel.fixed.coefficients(); checked by export_roms.py
  parameter     MEM_DIR = "mem"    // folder holding coef_p0.hex .. coef_p7.hex
) (
  input  logic                    clk,
  input  logic                    rst,
  input  logic                    in_valid,
  input  logic signed [IN_W-1:0]  in_i,
  input  logic signed [IN_W-1:0]  in_q,
  output logic                    out_valid,
  output logic signed [OUT_W-1:0] out_i,
  output logic signed [OUT_W-1:0] out_q
);

  localparam int AW    = $clog2(M);
  localparam int PW    = IN_W + COEF_W;          // one product
  localparam int ACC_W = PW + $clog2(TAPS);      // sum of TAPS products

  // ---------------------------------------------------------------------------
  // Position counter and "history is full" flag
  // ---------------------------------------------------------------------------
  logic [AW-1:0] m;          // position in the current block
  logic [2:0]    blocks;     // full blocks seen, saturates at 7
  logic          primed;     // 7 blocks of history exist

  always_ff @(posedge clk) begin
    if (rst) begin
      m <= '0; blocks <= '0;
    end else if (in_valid) begin
      m <= m + 1'b1;
      if (m == AW'(M - 1) && blocks != 3'd7) blocks <= blocks + 1'b1;
    end
  end
  assign primed = (blocks == 3'd7);

  // ---------------------------------------------------------------------------
  // s1: register the sample; synchronous reads of history and coefficients
  // ---------------------------------------------------------------------------
  logic                   v1;
  logic [AW-1:0]          m1;
  logic signed [IN_W-1:0] i1, q1;
  logic                   ok1;   // this sample completes a frame

  logic signed [2*IN_W-1:0]  hist_rd [TAPS-1];   // {Q, I} of blocks b-7 .. b-1
  logic signed [COEF_W-1:0]  coef_rd [TAPS];

  always_ff @(posedge clk) begin
    if (rst) v1 <= 1'b0;
    else     v1 <= in_valid;
    m1  <= m;
    i1  <= in_i;
    q1  <= in_q;
    ok1 <= primed;
  end

  // ---------------------------------------------------------------------------
  // History RAMs (one per tap) and coefficient ROMs (one per tap)
  // ---------------------------------------------------------------------------
  logic signed [2*IN_W-1:0] hist_wr [TAPS-1];   // value written back in s2

  genvar p;
  generate
    for (p = 0; p < TAPS - 1; p++) begin : g_hist
      logic [2*IN_W-1:0] ram [M];
      initial for (int a = 0; a < M; a++) ram[a] = '0;
      always_ff @(posedge clk) begin
        if (in_valid) hist_rd[p] <= ram[m];
        if (v1)       ram[m1]    <= hist_wr[p];
      end
    end
    for (p = 0; p < TAPS; p++) begin : g_coef
      logic [COEF_W-1:0] rom [M];
      initial $readmemh({MEM_DIR, "/coef_p", 8'h30 + 8'(p), ".hex"}, rom);
      always_ff @(posedge clk) if (in_valid) coef_rd[p] <= rom[m];
    end
  endgenerate

  // Shift the history by one block: tap p takes what tap p+1 held, the newest
  // tap takes the current sample.
  always_comb begin
    for (int t = 0; t < TAPS - 2; t++) hist_wr[t] = hist_rd[t + 1];
    hist_wr[TAPS - 2] = {q1, i1};
  end

  // ---------------------------------------------------------------------------
  // s2: products. Tap 0 is the oldest block, tap 7 the current sample.
  // ---------------------------------------------------------------------------
  logic                 v2, ok2;
  logic signed [PW-1:0] prod_i [TAPS], prod_q [TAPS];

  always_ff @(posedge clk) begin
    if (rst) v2 <= 1'b0;
    else     v2 <= v1;
    ok2 <= ok1;
    for (int t = 0; t < TAPS - 1; t++) begin
      // part-selects are unsigned in SystemVerilog: $signed keeps this a signed multiply
      prod_i[t] <= $signed(hist_rd[t][IN_W-1:0])      * coef_rd[t];
      prod_q[t] <= $signed(hist_rd[t][2*IN_W-1:IN_W]) * coef_rd[t];
    end
    prod_i[TAPS-1] <= i1 * coef_rd[TAPS-1];
    prod_q[TAPS-1] <= q1 * coef_rd[TAPS-1];
  end

  // ---------------------------------------------------------------------------
  // s3: sum the products in a registered two-level tree (exact, ACC_W bits).
  // A single-cycle 8-input sum chained five DSP adders and capped the clock
  // near 80 MHz on Artix-7; pairing first splits that path in half.
  // ---------------------------------------------------------------------------
  logic                    v3a, ok3a, v3, ok3;
  logic signed [ACC_W-1:0] pair_i [TAPS/2], pair_q [TAPS/2];
  logic signed [ACC_W-1:0] acc_i, acc_q;

  always_ff @(posedge clk) begin
    for (int t = 0; t < TAPS / 2; t++) begin
      pair_i[t] <= ACC_W'(prod_i[2*t]) + ACC_W'(prod_i[2*t+1]);
      pair_q[t] <= ACC_W'(prod_q[2*t]) + ACC_W'(prod_q[2*t+1]);
    end
    if (rst) v3a <= 1'b0;
    else     v3a <= v2;
    ok3a <= ok2;
  end

  always_ff @(posedge clk) begin
    logic signed [ACC_W-1:0] si, sq;
    si = '0; sq = '0;
    for (int t = 0; t < TAPS / 2; t++) begin
      si = si + pair_i[t];
      sq = sq + pair_q[t];
    end
    if (rst) v3 <= 1'b0;
    else     v3 <= v3a;
    ok3   <= ok3a;
    acc_i <= si;
    acc_q <= sq;
  end

  // ---------------------------------------------------------------------------
  // s4: round, saturate, output
  // ---------------------------------------------------------------------------
  logic signed [OUT_W-1:0] r_i, r_q;
  round_sat #(.IW(ACC_W), .S(SHIFT), .OW(OUT_W)) u_rs_i (.x(acc_i), .y(r_i));
  round_sat #(.IW(ACC_W), .S(SHIFT), .OW(OUT_W)) u_rs_q (.x(acc_q), .y(r_q));

  always_ff @(posedge clk) begin
    if (rst) out_valid <= 1'b0;
    else     out_valid <= v3 && ok3;
    out_i <= r_i;
    out_q <= r_q;
  end

endmodule
