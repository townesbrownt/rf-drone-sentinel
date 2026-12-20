// Townes Brown-Tomas
// Order-statistic CFAR: compares each channel with the median of the 33 channels
// around it (circular). Matches the second half of cells() in detect_fx.py.
//
// A frame of 256 codes is written to one half of a ping-pong RAM, then swept at two
// clocks per channel: the window is kept as a sorted list, so each step deletes the
// code that leaves, inserts the one that enters, and the median is simply entry 16.

module cfar_median
  import detector_pkg::*;
(
  input  logic               clk,
  input  logic               rst,
  input  logic               in_valid,
  input  logic [14:0]        in_code,
  input  logic [7:0]         in_k,
  input  logic               in_last,
  output logic               out_valid,
  output logic [7:0]         out_k,
  output logic               out_grow,
  output logic               out_seed,
  output logic signed [39:0] out_excess,  // power minus noise floor
  output logic [3:0]         out_level,   // for the screen: 0-15, 1.5 dB steps from 3 dB over the floor
  output logic               out_last
);

  localparam logic [14:0] EMPTY = '1;  // larger than any real code

  logic [14:0] ram [512];
  logic        bank, start;
  always_ff @(posedge clk) begin
    if (in_valid) ram[{bank, in_k}] <= in_code;
    start <= in_valid && in_last && !rst;
    if (rst) bank <= 1'b0;
    else if (in_valid && in_last) bank <= ~bank;
  end

  // Address sweep: cells -16..16 fill the window, then one new cell every other clock.
  // step counts inserted cells; the window is centred on step - 33 once 33 are in.
  logic        run, phase, rbank;
  logic [8:0]  step;
  logic [14:0] rd;
  logic        ins_v, del_v, ins_last;
  logic        filling;
  assign filling = step < 9'd33;

  always_ff @(posedge clk) begin
    rd    <= ram[{rbank, 8'(step) - 8'd16}];
    ins_v <= 1'b0;
    del_v <= 1'b0;
    ins_last <= step == 9'd287;
    if (start) begin
      run <= 1'b1; phase <= 1'b0; step <= '0; rbank <= ~bank;
    end else if (run) begin
      if (filling || phase) begin
        ins_v <= 1'b1;
        step  <= step + 9'd1;
        if (step == 9'd287) run <= 1'b0;
      end else begin
        del_v <= 1'b1;
      end
      phase <= filling ? 1'b0 : ~phase;
    end
    if (rst) begin run <= 1'b0; ins_v <= 1'b0; del_v <= 1'b0; end
  end

  // Arrival order (for the leaving cell and the centre) and sorted order.
  logic [14:0] win [33];
  logic [14:0] srt [33];
  logic [5:0]  fill;
  logic [32:0] above_new, from_old;  // srt[i] > new code; srt[i] >= leaving code
  logic        med_v, med_last;
  logic [7:0]  med_k;

  always_comb
    for (int n = 0; n < 33; n++) begin
      above_new[n] = srt[n] > rd;
      from_old[n]  = srt[n] >= win[32];
    end

  always_ff @(posedge clk) begin
    if (ins_v) begin
      win[0] <= rd;
      for (int n = 1; n < 33; n++) win[n] <= win[n-1];
      srt[0] <= above_new[0] ? rd : srt[0];
      for (int n = 1; n < 33; n++)
        if (above_new[n]) srt[n] <= above_new[n-1] ? srt[n-1] : rd;
    end else if (del_v) begin
      for (int n = 0; n < 32; n++) if (from_old[n]) srt[n] <= srt[n+1];
      srt[32] <= EMPTY;
    end
    if (rst || start) begin
      for (int n = 0; n < 33; n++) srt[n] <= EMPTY;
      fill <= '0;
    end else if (ins_v && fill != 6'd33) fill <= fill + 6'd1;

    med_v    <= ins_v && fill >= 6'd32 && !rst;
    med_last <= ins_last;
    if (rst || start) med_k <= 8'hFF;
    else if (ins_v && fill >= 6'd32) med_k <= med_k + 8'd1;
  end

  // Threshold: power > floor * T, with T in 1/256ths, all in integers.
  logic        v1, v2, v3, l1, l2, l3;
  logic [7:0]  k1, k2, k3;
  logic [14:0] p1, f1;
  logic [19:0] grow_m, seed_m;
  logic [4:0]  fe2;
  logic [38:0] p2, f2, p3, f3;
  logic [49:0] grow_t, seed_t;
  logic signed [15:0] rel;           // log-like difference, 512 = 3 dB
  logic [3:0]         lev;

  always_ff @(posedge clk) begin
    p1 <= win[16]; f1 <= srt[16]; k1 <= med_k; l1 <= med_last;

    p2 <= 39'(p1[9:0]) << p1[14:10];
    f2 <= 39'(f1[9:0]) << f1[14:10];
    grow_m <= f1[9:0] * T_GROW;
    seed_m <= f1[9:0] * T_SEED;
    fe2 <= f1[14:10]; k2 <= k1; l2 <= l1;

    rel <= $signed({2'b0, p1[14:10], 9'd0}) + $signed({6'd0, p1[9:0]})
         - $signed({2'b0, f1[14:10], 9'd0}) - $signed({6'd0, f1[9:0]}) - 16'sd512;
    lev <= rel < 0 ? 4'd0 : rel >= 16'sd4096 ? 4'd15 : rel[11:8];
    out_level <= lev;

    grow_t <= 50'(grow_m) << fe2;
    seed_t <= 50'(seed_m) << fe2;
    p3 <= p2; f3 <= f2; k3 <= k2; l3 <= l2;

    out_grow   <= {3'd0, p3, 8'd0} > grow_t;
    out_seed   <= {3'd0, p3, 8'd0} > seed_t;
    out_excess <= $signed({1'b0, p3}) - $signed({1'b0, f3});
    out_k <= k3; out_last <= l3;

    if (rst) {v1, v2, v3, out_valid} <= '0;
    else     {v1, v2, v3, out_valid} <= {med_v, v1, v2, v3};
  end

endmodule
