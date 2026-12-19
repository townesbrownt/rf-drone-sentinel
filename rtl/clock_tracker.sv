// Townes Brown-Tomas
// Decides drone / not drone for each burst and raises the link alert. Matches track()
// and alerts() in src/sentinel/detect_fx.py.
//
// A burst whose length and width fit an ExpressLRS packet is compared with earlier ones
// of the same mode: how many start on the same packet clock? The min_hits ROM holds how
// many are needed for the match to be less than a 1 in 10,000 coincidence.

module clock_tracker
  import detector_pkg::*;
#(
  parameter MEM_DIR = "mem"
) (
  input  logic        clk,
  input  logic        rst,
  input  logic        in_valid,
  input  logic [31:0] in_start,
  input  logic [10:0] in_len,
  input  logic [7:0]  in_lo,
  input  logic [7:0]  in_hi,
  input  logic [31:0] in_closed,
  output logic        out_valid,
  output logic [31:0] out_start,
  output logic [10:0] out_len,
  output logic [7:0]  out_lo,
  output logic [7:0]  out_hi,
  output logic [2:0]  out_mode,      // index into the ELRS mode table, 7 = none
  output logic        out_drone,
  output logic        alert,         // pulses with out_valid
  output logic        fifo_full      // sticky: a burst was lost
);

  // ---------------------------------------------------------------------------
  // Input FIFO: up to 32 bursts can end in one frame
  // ---------------------------------------------------------------------------
  logic [90:0] fifo [64];
  logic [90:0] head;
  logic [6:0]  wp, rp;
  logic        pop, empty;
  assign empty = wp == rp;

  always_ff @(posedge clk) begin
    head <= fifo[rp[5:0]];
    if (in_valid) begin
      if (wp - rp == 7'd64) fifo_full <= 1'b1;
      else begin
        fifo[wp[5:0]] <= {in_closed, in_start, in_len, in_lo, in_hi};
        wp <= wp + 7'd1;
      end
    end
    if (pop) rp <= rp + 7'd1;
    if (rst) begin wp <= '0; rp <= '0; fifo_full <= 1'b0; end
  end

  typedef enum logic [2:0] {IDLE, LOAD, FIT, PHASE, SCAN, LOOKUP, JUDGE, DECIDE} state_t;
  state_t      st;
  logic [31:0] start, closed;
  logic [10:0] len;
  logic [7:0]  lo, hi;
  logic [8:0]  f;                    // centre in half-channels
  logic [2:0]  mode, fit;
  logic [12:0] period;
  logic [12:0] rem;
  logic [34:0] sh;                   // start in 8 us ticks, shifted out MSB first
  logic [5:0]  bitn;
  logic [8:0]  width;
  assign pop   = st == LOAD;
  assign f     = {1'b0, lo} + {1'b0, hi};
  assign width = {1'b0, hi} - {1'b0, lo} + 9'd1;

  always_comb begin
    fit = 3'd7;
    for (int m = 0; m < N_MODES; m++)
      if (len >= LEN_MIN[m] && len <= LEN_MAX[m]) fit = 3'(m);
    if (width < WIDTH_MIN || width > WIDTH_MAX) fit = 3'd7;
  end

  logic [13:0] rem2;
  logic [12:0] rem_n;
  assign rem2  = {rem, sh[34]};
  assign rem_n = rem2 >= {1'b0, period} ? 13'(rem2 - {1'b0, period}) : rem2[12:0];

  // ---------------------------------------------------------------------------
  // History of candidate bursts, scanned newest first at one entry per clock
  // ---------------------------------------------------------------------------
  logic [56:0] hist [1024];          // {mode, start, phase, f}
  logic [56:0] h;
  logic [9:0]  wr, ra;
  logic [10:0] count, left;
  logic        s1, s2, s3, e1, e2, e3;

  logic signed [33:0] age2;
  logic [12:0] dph2, circ3;
  logic        same2, same3, hop2, hop3, old3, late3;

  logic [8:0]  n, hits;
  logic        hopped, stop;
  logic [8:0]  df;
  logic [8:0]  hf;
  logic [12:0] hph;
  assign hf  = h[8:0];
  assign hph = h[21:9];
  assign df  = f > hf ? f - hf : hf - f;

  always_ff @(posedge clk) begin
    h <= hist[ra];
    // s2: age, phase distance
    age2  <= $signed({2'b0, start}) - $signed({2'b0, h[53:22]});
    dph2  <= rem > hph ? rem - hph : hph - rem;
    same2 <= h[56:54] == mode;
    hop2  <= df >= MIN_HOP;
    // s3: tests
    old3  <= age2 > $signed({21'd0, WINDOW[mode]}) + 34'sd1024;
    same3 <= same2 && age2 >= 0 && age2 <= $signed({21'd0, WINDOW[mode]});
    late3 <= {age2, 4'd0} >= {25'd0, period};          // at least half a period apart
    circ3 <= period - dph2 < dph2 ? period - dph2 : dph2;
    hop3  <= hop2;
  end

  logic [7:0] rom [4096];
  logic [7:0] need;
  initial $readmemh({MEM_DIR, "/min_hits.hex"}, rom);
  always_ff @(posedge clk) need <= rom[{mode, n}];

  // ---------------------------------------------------------------------------
  // Link alert: this burst plus two more in 250 ms, at least one on another channel
  // ---------------------------------------------------------------------------
  logic        drone;
  logic [31:0] last0, last1, t_diff; // report times: last two drone bursts, last on another channel
  logic        ok0, ok1, ok_diff;
  logic        far, near0, near1, near_d;
  logic [8:0]  f_last, dfl;
  assign dfl = f > f_last ? f - f_last : f_last - f;

  always_ff @(posedge clk) begin     // registered for DECIDE: one clock would not meet 100 MHz
    drone  <= mode != 3'd7 && n != '0 && hits >= {1'b0, need} && hopped;
    far    <= ok1 && dfl >= MIN_HOP;
    near0  <= ok0 && closed - last0 <= ALERT_WINDOW;
    near1  <= closed - last1 <= ALERT_WINDOW;
    near_d <= ok_diff && closed - t_diff <= ALERT_WINDOW;
  end

  always_ff @(posedge clk) begin
    out_valid <= 1'b0;
    alert     <= 1'b0;
    case (st)
      IDLE: if (!empty) st <= LOAD;    // head is valid one clock after rp settles

      LOAD: begin
        {closed, start, len, lo, hi} <= head;
        st <= FIT;
      end

      FIT: begin
        mode   <= fit;
        n <= '0; hits <= '0; hopped <= 1'b0; stop <= 1'b0;
        rem    <= '0;
        sh     <= {start, 3'd0};
        bitn   <= 6'd35;
        period <= fit == 3'd7 ? 13'd0 : INTERVAL[fit];
        if (fit == 3'd7) st <= JUDGE;  // Icarus has no enum-typed ?:
        else             st <= PHASE;
      end

      PHASE: begin                     // start mod period, one bit per clock
        rem  <= rem_n;
        sh   <= sh << 1;
        bitn <= bitn - 6'd1;
        ra   <= wr - 10'd1;
        left <= count;
        {s1, s2, s3, e1, e2, e3} <= '0;
        if (bitn == 6'd1) st <= SCAN;
      end

      SCAN: begin
        ra <= ra - 10'd1;
        if (left != '0) left <= left - 11'd1;
        s1 <= left != '0; s2 <= s1; s3 <= s2;
        e1 <= left == '0; e2 <= e1; e3 <= e2;
        if (s3 && !stop) begin
          if (old3 || n == 9'd511) stop <= 1'b1;
          else if (same3) begin
            n <= n + 9'd1;
            if (late3 && circ3 <= TOL) begin
              hits   <= hits + 9'd1;
              hopped <= hopped | hop3;
            end
          end
        end
        if (stop || e3) st <= LOOKUP;
      end

      LOOKUP: begin                    // ROM read; remember this candidate
        hist[wr] <= {mode, start, rem, f};
        wr <= wr + 10'd1;
        if (!count[10]) count <= count + 11'd1;
        st <= JUDGE;
      end

      JUDGE: st <= DECIDE;

      DECIDE: begin
        out_valid <= 1'b1;
        out_start <= start; out_len <= len; out_lo <= lo; out_hi <= hi;
        out_mode  <= mode;
        out_drone <= drone;
        alert     <= drone && near0 && (far ? near1 : near_d);
        if (drone) begin
          last0 <= last1; ok0 <= ok1;
          last1 <= closed; ok1 <= 1'b1;
          if (far) begin t_diff <= last1; ok_diff <= 1'b1; end
          f_last <= f;
        end
        st <= IDLE;
      end

      default: st <= IDLE;
    endcase

    if (rst) begin
      st <= IDLE; wr <= '0; count <= '0;
      ok0 <= 1'b0; ok1 <= 1'b0; ok_diff <= 1'b0;
      out_valid <= 1'b0; alert <= 1'b0;
    end
  end

endmodule
