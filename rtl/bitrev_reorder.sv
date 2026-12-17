// Townes Brown-Tomas
// Puts the FFT output back in natural channel order. A DIF FFT produces bin
// bitrev(i) as its i-th output. Two banks of N entries: one bank is written at
// address bitrev(i) while the other, full from the previous frame, is read out
// at address 0, 1, ..., N-1. One read per write, so output pace = input pace,
// one frame late.

module bitrev_reorder #(
  parameter int N = 256,
  parameter int W = 18
) (
  input  logic                    clk,
  input  logic                    rst,
  input  logic                    in_valid,
  input  logic signed [W-1:0]     in_re,
  input  logic signed [W-1:0]     in_im,
  output logic                    out_valid,
  output logic signed [W-1:0]     out_re,
  output logic signed [W-1:0]     out_im,
  output logic [$clog2(N)-1:0]    out_k,     // channel index (0 = DC)
  output logic                    out_last   // k = N-1
);

  localparam int AW = $clog2(N);

  logic [AW-1:0]    i;       // write count within the frame (also the read address)
  logic             bank;    // bank being written
  logic             full;    // the other bank holds a complete frame
  logic [2*W-1:0]   mem [2*N];

  function automatic logic [AW-1:0] bitrev(input logic [AW-1:0] a);
    for (int b = 0; b < AW; b++) bitrev[b] = a[AW-1-b];
  endfunction

  always_ff @(posedge clk) begin
    if (rst) begin
      i <= '0; bank <= 1'b0; full <= 1'b0; out_valid <= 1'b0;
    end else begin
      out_valid <= in_valid && full;
      if (in_valid) begin
        mem[{bank, bitrev(i)}] <= {in_im, in_re};
        {out_im, out_re} <= mem[{~bank, i}];
        out_k    <= i;
        out_last <= (i == AW'(N - 1));
        i <= i + 1'b1;
        if (i == AW'(N - 1)) begin
          bank <= ~bank;
          full <= 1'b1;
        end
      end
    end
  end

endmodule
