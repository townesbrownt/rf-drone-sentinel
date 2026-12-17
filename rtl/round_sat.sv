// Townes Brown-Tomas
// Arithmetic right shift by S with convergent rounding (ties to even), then
// saturation to OW bits. Purely combinational. Matches rshift_round() and
// saturate() in src/sentinel/fixed.py bit for bit.
//
// Why ties-to-even: the FFT halves the signal 8 times. Round-half-up would add
// +0.5 LSB of bias at every tie and the bias builds up into a DC offset.

module round_sat #(
  parameter int IW = 20,  // input width
  parameter int S  = 1,   // shift, must be >= 1
  parameter int OW = 18   // output width
) (
  input  logic signed [IW-1:0] x,
  output logic signed [OW-1:0] y
);

  localparam int QW = IW - S + 1;  // quotient plus one bit for the rounding carry

  logic signed [QW-1:0] q;
  logic [S-1:0]         r;
  logic                 inc;

  always_comb begin
    q   = QW'(x >>> S);
    r   = x[S-1:0];
    /* verilator lint_off CMPCONST */  // r > half is constant false when S = 1
    inc = (r > (1 << (S - 1))) || ((r == (1 << (S - 1))) && q[0]);
    /* verilator lint_on CMPCONST */
    q   = q + QW'(inc);
    if (q > QW'((1 <<< (OW - 1)) - 1))      y = {1'b0, {(OW - 1){1'b1}}};  // max positive
    else if (q < -QW'(1 <<< (OW - 1)))      y = {1'b1, {(OW - 1){1'b0}}};  // max negative
    else                                    y = OW'(q);
  end

endmodule
