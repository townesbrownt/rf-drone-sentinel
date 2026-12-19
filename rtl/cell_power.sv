// Townes Brown-Tomas
// Averages |Y|^2 of each channel over 8 channelizer frames and compresses it to a
// 15-bit power code {exponent[4:0], mantissa[9:0]}. Codes compare like powers.
// Matches the first half of cells() in src/sentinel/detect_fx.py.
//
// Input: channelizer m_axis (channel k in natural FFT order). Output: one code per
// channel every 8th frame, k converted to frequency order (0 = lowest frequency).

module cell_power (
  input  logic        clk,
  input  logic        rst,
  input  logic        in_valid,
  input  logic [35:0] in_data,
  input  logic [7:0]  in_k,
  input  logic        in_last,
  output logic        out_valid,
  output logic [14:0] out_code,
  output logic [7:0]  out_k,
  output logic        out_last
);

  logic signed [17:0] i, q;
  assign i = $signed(in_data[17:0]);
  assign q = $signed(in_data[35:18]);

  logic [2:0] frame;
  always_ff @(posedge clk)
    if (rst) frame <= '0;
    else if (in_valid && in_last) frame <= frame + 3'd1;

  // Stage 1: squares. Stage 2: sum, and the running total comes out of RAM. Stage 3: add.
  logic        v1, v2, v3, first1, first2, full1, full2, full3;
  logic [7:0]  k1, k2, k3;
  logic [34:0] ii, qq;
  logic [35:0] pw;
  logic [38:0] total [256];
  logic [38:0] old, sum;

  always_ff @(posedge clk) begin
    ii <= 35'(i * i);
    qq <= 35'(q * q);
    k1 <= in_k; first1 <= frame == 3'd0; full1 <= frame == 3'd7;

    pw  <= {1'b0, ii} + {1'b0, qq};
    old <= total[k1];
    k2  <= k1; first2 <= first1; full2 <= full1;

    sum <= (first2 ? 39'd0 : old) + {3'd0, pw};
    k3  <= k2; full3 <= full2;
    if (v3) total[k3] <= sum;

    if (rst) {v1, v2, v3} <= '0;
    else     {v1, v2, v3} <= {in_valid, v1, v2};
  end

  // Stage 4: exponent = bit length - 10, at least 0. Stage 5: mantissa.
  logic        v4;
  logic [7:0]  k4;
  logic [4:0]  e, e4;
  logic [38:0] s4;
  always_comb begin
    e = '0;
    for (int b = 10; b < 39; b++) if (sum[b]) e = 5'(b - 9);
  end

  always_ff @(posedge clk) begin
    e4 <= e; s4 <= sum; k4 <= k3;
    out_code <= {e4, 10'(s4 >> e4)};
    out_k    <= k4 ^ 8'h80;
    out_last <= k4 == 8'hFF;
    if (rst) {v4, out_valid} <= '0;
    else     {v4, out_valid} <= {v3 && full3, v4};
  end

endmodule
