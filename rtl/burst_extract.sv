// Townes Brown-Tomas
// Follows occupied channel runs from frame to frame in 32 burst slots and reports each
// burst when it ends. Matches bursts() in src/sentinel/detect_fx.py.
//
// While a frame's 256 cells arrive: mask steady channels, collect runs.
// Then, in the gap before the next frame:
//   MATCH/MERGE  give each run to the slots it touches, merging them, or to a free slot
//   CLOSE        report slots that ended; two reads of the channel powers find the bandwidth
//   ACCUM        add this frame's excess power to every channel a slot covers, clear the rest

module burst_extract
  import detector_pkg::*;
(
  input  logic               clk,
  input  logic               rst,
  input  logic               in_valid,
  input  logic [7:0]         in_k,
  input  logic               in_grow,
  input  logic               in_seed,
  input  logic signed [39:0] in_excess,
  input  logic               in_last,
  output logic               out_valid,
  output logic [31:0]        out_start,   // first frame
  output logic [10:0]        out_len,     // frames
  output logic [7:0]         out_lo,      // first and last occupied channel
  output logic [7:0]         out_hi,
  output logic [31:0]        out_closed,  // frame in which it was reported
  output logic               slots_full,  // sticky: a run found no free slot
  output logic               overrun      // sticky: a frame arrived before the last one was done
);

  // ---------------------------------------------------------------------------
  // Steady-channel mask: leaky on-counter per channel
  // ---------------------------------------------------------------------------
  // A neighbour's hit counts too (a slow chirp between two channels alternates, and leakage
  // flickers beside a carrier), so the counter of channel k is updated when k + 1 arrives.
  logic [6:0]         on_ram [256];
  logic               fresh;             // first frame after reset: RAM contents are stale
  logic               a_v, a_grow, a_seed, a_last;
  logic [7:0]         a_k;
  logic signed [39:0] a_ex;
  logic [6:0]         on_rd, on_old;
  logic               steady;

  always_ff @(posedge clk) begin
    on_rd <= on_ram[in_k];
    a_k <= in_k; a_grow <= in_grow; a_seed <= in_seed; a_ex <= in_excess; a_last <= in_last;
    a_v <= in_valid && !rst;
    if (rst) fresh <= 1'b1;
    else if (a_v && a_last) fresh <= 1'b0;
  end
  assign on_old = fresh ? 7'd0 : on_rd;
  assign steady = on_old >= STEADY;

  logic       p_grow, p_near, flush, near, on_we;   // p_*: the previous channel
  logic [6:0] p_on;
  logic [7:0] on_up;
  assign near  = p_near || (a_v && a_grow);         // p_near: hit in channel k - 1 or k
  assign on_up = {1'b0, p_on} + 8'd1;
  assign on_we = flush || (a_v && a_k != 8'd0);
  always_ff @(posedge clk) begin
    if (on_we) begin
      if (near) on_ram[flush ? 8'd255 : a_k - 8'd1] <= on_up > {1'b0, STEADY + DECAY} ? STEADY + DECAY : on_up[6:0];
      else      on_ram[flush ? 8'd255 : a_k - 8'd1] <= p_on > DECAY ? p_on - DECAY : 7'd0;
    end
    flush <= a_v && a_last && !rst;
    if (a_v) begin
      p_on   <= on_old;
      p_grow <= a_grow;
      p_near <= a_grow || (a_k != 8'd0 && p_grow);
    end
  end

  // ---------------------------------------------------------------------------
  // Runs of this frame (single-channel gaps bridged), and the masked excess power
  // ---------------------------------------------------------------------------
  logic signed [39:0] ex_ram [256];
  logic [16:0]        run_ram [128];     // {seeded, last, first}
  logic [6:0]         n_runs;
  logic               open, o_seed, frame_done;
  logic [7:0]         o_lo, o_hi;
  logic               hit;
  assign hit = a_v && a_grow && !steady;

  logic        b_v, b_last;              // the last cell may close one run and hold another
  logic        push;
  logic [16:0] push_d;
  always_comb begin
    push   = 1'b0;
    push_d = {o_seed, o_hi, o_lo};
    if (hit && open && a_k - o_hi > 8'd2) push = 1'b1;
    if (b_v && b_last && open)            push = 1'b1;
  end

  always_ff @(posedge clk) begin
    if (a_v) ex_ram[a_k] <= steady ? 40'sd0 : a_ex;
    b_v <= a_v && !rst; b_last <= a_last;
    frame_done <= b_v && b_last && !rst;
    if (push) run_ram[n_runs] <= push_d;

    if (hit) begin
      if (!open || a_k - o_hi > 8'd2) begin o_lo <= a_k; o_seed <= a_seed; end
      else o_seed <= o_seed | a_seed;
      o_hi <= a_k;
      open <= 1'b1;
    end
    if (b_v && b_last) open <= 1'b0;
    if (rst) open <= 1'b0;
  end

  // ---------------------------------------------------------------------------
  // Slots
  // ---------------------------------------------------------------------------
  logic [31:0] act, sd;
  logic [7:0]  k0 [32], k1 [32];
  logic [10:0] age [32];                 // frames since the first hit
  logic [2:0]  idle [32];                // frames since the last hit

  typedef enum logic [3:0] {IDLE, NEXT, READ, MATCH, MERGE, STORE, CLOSE, PEAK, SPAN, EMIT, ACCUM} state_t;
  state_t      st;
  logic [31:0] t;                        // frame number
  // shortcut: t wraps after 76 h and packet clocks are relearned, widen it for longer unattended runs
  logic [6:0]  r;                        // run index
  logic [31:0] touch;
  logic [16:0] run_q;
  logic [4:0]  dest, j;
  logic        have;
  logic [7:0]  c0, c1;                   // merged slot being built
  logic [10:0] cage;
  logic        csd;
  logic [5:0]  i;                        // slot being closed
  logic [31:0] free;
  assign free = ~act;

  function automatic logic [4:0] lowest(input logic [31:0] x);
    lowest = '0;
    for (int n = 31; n >= 0; n--) if (x[n]) lowest = 5'(n);
  endfunction
  assign j = lowest(touch);

  // Channel power accumulators: worst case 1024 frames of 2^39
  logic signed [50:0] acc [256];
  logic               stale;             // accumulators not yet cleared after reset
  logic [8:0]         a;                 // address sweep
  logic signed [50:0] acc_q, acc_q2, peak;
  logic signed [39:0] ex_q, ex_q2;
  logic [7:0]         a1, a2, span_lo, span_hi;
  logic               s1, s2, found, cov2;
  logic [31:0]        cov;
  logic signed [50:0] acc_n;

  always_comb
    for (int n = 0; n < 32; n++) cov[n] = act[n] && a1 >= k0[n] && a1 <= k1[n];
  assign acc_n = cov2 ? (stale ? 51'sd0 : acc_q2) + 51'(ex_q2) : 51'sd0;

  always_ff @(posedge clk) begin
    acc_q <= acc[a[7:0]];
    ex_q  <= ex_ram[a[7:0]];
    a1    <= a[7:0];
    acc_q2 <= acc_q; ex_q2 <= ex_q; a2 <= a1; cov2 <= |cov;
    if (st == ACCUM && s2) acc[a2] <= acc_n;
  end

  always_ff @(posedge clk) begin
    out_valid <= 1'b0;
    run_q <= run_ram[r];
    if (push) n_runs <= n_runs + 7'd1;

    case (st)
      IDLE: if (frame_done) begin
        for (int n = 0; n < 32; n++) begin
          age[n] <= age[n] + 11'd1;
          if (idle[n] != 3'd7) idle[n] <= idle[n] + 3'd1;
        end
        r  <= '0;
        st <= NEXT;
      end

      NEXT: if (r == n_runs) begin
        i <= '0; n_runs <= '0; st <= CLOSE;
      end else st <= READ;

      READ: begin                        // run_q now holds run r
        for (int n = 0; n < 32; n++)
          touch[n] <= act[n] && {1'b0, k0[n]} <= {1'b0, run_q[15:8]} + 9'd1
                             && {1'b0, run_q[7:0]} <= {1'b0, k1[n]} + 9'd1;
        c0 <= run_q[7:0]; c1 <= run_q[15:8]; csd <= run_q[16]; cage <= '0;
        have <= 1'b0;
        st <= MATCH;
      end

      MATCH: begin
        r <= r + 7'd1;
        if (|touch)     st <= MERGE;
        else if (|free) begin dest <= lowest(free); st <= STORE; end
        else            begin slots_full <= 1'b1; st <= NEXT; end
      end

      MERGE: begin
        if (k0[j] < c0)    c0   <= k0[j];
        if (k1[j] > c1)    c1   <= k1[j];
        if (age[j] > cage) cage <= age[j];
        csd <= csd | sd[j];
        if (!have) dest <= j; else act[j] <= 1'b0;
        have     <= 1'b1;
        touch[j] <= 1'b0;
        if ((touch & (touch - 32'd1)) == '0) st <= STORE;
      end

      STORE: begin
        act[dest] <= 1'b1; sd[dest] <= csd;
        k0[dest] <= c0; k1[dest] <= c1; age[dest] <= cage; idle[dest] <= '0;
        st <= NEXT;
      end

      CLOSE: begin
        a <= '0; s1 <= 1'b0; s2 <= 1'b0; found <= 1'b0;
        peak <= '0;
        if (i == 6'd32) st <= ACCUM;
        else if (act[i[4:0]] && (idle[i[4:0]] > GAP || age[i[4:0]] >= MAX_LEN - 11'd1)) begin
          act[i[4:0]] <= 1'b0;
          c0 <= k0[i[4:0]]; c1 <= k1[i[4:0]];
          out_start <= t - 32'(age[i[4:0]]);
          out_len   <= age[i[4:0]] - 11'(idle[i[4:0]]) + 11'd1;
          i <= i + 6'd1;
          if (sd[i[4:0]] && age[i[4:0]] - 11'(idle[i[4:0]]) + 11'd1 >= MIN_LEN) begin
            a  <= {1'b0, k0[i[4:0]]};
            st <= PEAK;
          end
        end else i <= i + 6'd1;
      end

      // Pass 1: strongest channel. s1 marks acc_q valid for address a1.
      PEAK: begin
        a  <= a + 9'd1;
        s1 <= a <= {1'b0, c1};
        if (s1 && acc_q > peak) peak <= acc_q;
        if (s1 && a1 == c1) begin a <= {1'b0, c0}; s1 <= 1'b0; st <= SPAN; end
      end

      // Pass 2: first and last channel within 6 dB of it
      SPAN: begin
        a  <= a + 9'd1;
        s1 <= a <= {1'b0, c1};
        if (s1 && peak != '0 && 53'(acc_q) * 53'sd4 >= 53'(peak)) begin
          if (!found) span_lo <= a1;
          span_hi <= a1;
          found   <= 1'b1;
        end
        if (s1 && a1 == c1) st <= EMIT;
      end

      EMIT: begin
        out_valid <= found;              // no net power in any channel: not a burst
        out_lo <= span_lo; out_hi <= span_hi; out_closed <= t;
        st <= CLOSE;
      end

      ACCUM: begin                       // read, cover test, write: 3-stage sweep
        a  <= a + 9'd1;
        s1 <= !a[8];
        s2 <= s1;
        if (s2 && a2 == 8'hFF) begin
          stale <= 1'b0; t <= t + 32'd1; st <= IDLE;
        end
      end

      default: st <= IDLE;
    endcase

    if (a_v && st != IDLE) overrun <= 1'b1;

    if (rst) begin
      st <= IDLE; act <= '0; n_runs <= '0; t <= '0; stale <= 1'b1;
      slots_full <= 1'b0; overrun <= 1'b0; out_valid <= 1'b0;
    end
  end

endmodule
