// Townes Brown-Tomas
// The detector's own screen: a scrolling waterfall on 640x480 VGA, drone bursts in copper,
// and an alert lamp. Matches picture() in src/sentinel/display_fx.py pixel for pixel.
//
// No frame buffer and no processor: 256 rows x 256 channels live in block RAM, and the
// picture is computed as the beam moves. Pixel clock = clk / CE_DIV (100 MHz / 4 = 25 MHz).

module waterfall_vga
  import detector_pkg::*;
#(
  parameter     MEM_DIR   = "mem",
  parameter int CE_DIV    = 4,
  parameter int ROW_SHIFT = 5            // 2^ROW_SHIFT averaged frames per row (peak hold)
) (
  input  logic        clk,
  input  logic        rst,
  input  logic        cell_valid,        // one 256-channel frame at a time, in order
  input  logic [7:0]  cell_k,
  input  logic [3:0]  cell_level,
  input  logic        cell_last,
  input  logic        burst_valid,
  input  logic        burst_drone,
  input  logic [31:0] burst_start,
  input  logic [10:0] burst_len,
  input  logic [7:0]  burst_lo,
  input  logic [7:0]  burst_hi,
  input  logic        alert,
  output logic        vga_hsync,         // active low
  output logic        vga_vsync,
  output logic        vga_de,            // high on the 640x480 visible pixels
  output logic [11:0] vga_rgb
);

  // ---- Waterfall memory. A frame's row is its number >> ROW_SHIFT, modulo 256.
  logic [31:0] t;                        // frame number, as in burst_extract
  logic [7:0]  row;
  logic        fresh;                    // first frame of a row: start the peak hold over
  assign row   = 8'(t >> ROW_SHIFT);
  assign fresh = (t & ((32'd1 << ROW_SHIFT) - 32'd1)) == 32'd0;

  logic [3:0]  lvl_ram [65536];
  logic [3:0]  held [256];
  logic        w_v, w_fresh;
  logic [7:0]  w_k, w_row;
  logic [3:0]  w_lvl;
  always_ff @(posedge clk) begin
    w_v <= cell_valid && !rst;
    w_fresh <= fresh; w_row <= row; w_k <= cell_k;
    w_lvl <= fresh || cell_level > held[cell_k] ? cell_level : held[cell_k];
    if (w_v) begin
      held[w_k] <= w_lvl;
      lvl_ram[{w_row, w_k}] <= w_lvl;
    end
    if (rst) t <= '0;
    else if (cell_valid && cell_last) t <= t + 32'd1;
  end

  // ---- Drone marks, 1 bit per cell. A new row clears its marks; the painter fills boxes in between.
  // 32 waiting boxes are enough: the tracker needs over 40 clocks per drone decision, a short packet paints in
  // about 20 and the longest in about 100, and long packets cannot end often enough to fill the queue.
  typedef struct packed {
    logic [7:0] r0, r1, lo, hi;
  } box_t;
  box_t       boxes [32];
  box_t       nb, head;
  logic [5:0] wp, rp;
  logic       painting;
  logic [7:0] pr, pk, p_r1, p_lo, p_hi;
  assign head = boxes[rp[4:0]];
  logic [31:0] burst_end;
  assign burst_end = burst_start + 32'(burst_len) - 32'd1;
  assign nb = '{r0: 8'(burst_start >> ROW_SHIFT), r1: 8'(burst_end >> ROW_SHIFT), lo: burst_lo, hi: burst_hi};

  logic        mark_ram [65536];
  logic        m_we, m_d;
  logic [15:0] m_a;
  always_ff @(posedge clk) begin
    if (burst_valid && burst_drone) begin
      boxes[wp[4:0]] <= nb;
      wp <= wp + 6'd1;
    end
    m_we <= 1'b0;
    if (w_v && w_fresh) begin
      m_we <= 1'b1; m_d <= 1'b0; m_a <= {w_row, w_k};
    end else if (painting) begin
      m_we <= 1'b1; m_d <= 1'b1; m_a <= {pr, pk};
      pk <= pk + 8'd1;
      if (pk == p_hi) begin
        pk <= p_lo;
        pr <= pr + 8'd1;
        if (pr == p_r1) painting <= 1'b0;
      end
    end else if (wp != rp) begin
      pr <= head.r0; pk <= head.lo;
      p_r1 <= head.r1; p_lo <= head.lo; p_hi <= head.hi;
      rp <= rp + 6'd1;
      painting <= 1'b1;
    end
    if (m_we) mark_ram[m_a] <= m_d;
    if (rst) begin wp <= '0; rp <= '0; painting <= 1'b0; m_we <= 1'b0; end
  end

  // ---- Alert lamp: lit for ALERT_WINDOW frames (250 ms) after the last alert
  logic [11:0] hold;
  always_ff @(posedge clk)
    if (rst) hold <= '0;
    else if (alert) hold <= 12'(ALERT_WINDOW);
    else if (cell_valid && cell_last && hold != '0) hold <= hold - 12'd1;

  // ---- Beam: 800 x 525 clocks per picture, 59.5 Hz at 25 MHz
  logic [$clog2(CE_DIV+1)-1:0] div;
  logic       ce;
  logic [9:0] x, y;
  logic [7:0] top;                       // newest row, fixed for a whole picture so it never tears
  logic [8:0] shown;                     // rows written since reset, up to 256
  logic       lit;
  always_ff @(posedge clk) begin
    ce  <= 32'(div) == CE_DIV - 1;
    div <= 32'(div) == CE_DIV - 1 ? '0 : div + 1'b1;
    if (ce) begin
      x <= x == 10'd799 ? '0 : x + 10'd1;
      if (x == 10'd799) y <= y == 10'd524 ? '0 : y + 10'd1;
      if (x == 10'd799 && y == 10'd524) begin
        lit <= hold != '0;
        // the newest row that has a complete frame in it
        top <= 8'((t - 32'd1) >> ROW_SHIFT);
        shown <= t == '0 ? 9'd0 : ((t - 32'd1) >> ROW_SHIFT) >= 32'd255 ? 9'd256 : 9'((t - 32'd1) >> ROW_SHIFT) + 9'd1;
      end
    end
    if (rst) begin div <= '0; ce <= 1'b0; x <= '0; y <= '0; top <= '0; shown <= '0; lit <= 1'b0; end
  end

  // ---- Pixel pipeline, one stage per pixel clock
  logic        in_wf, in_txt;
  logic [7:0]  ch, r;                    // channel, and rows down from the newest
  logic [6:0]  line;                     // text line: 40 above the waterfall, 40 below
  assign in_wf  = x >= 10'd64 && x < 10'd576 && y >= 10'd40 && y < 10'd440;
  assign in_txt = x < 10'd640 && (y < 10'd40 || (y >= 10'd440 && y < 10'd480));
  assign ch = 8'((x - 10'd64) >> 1);
  assign r  = 8'((y - 10'd40) >> 1);
  assign line = y < 10'd40 ? y[6:0] : 7'(y - 10'd400);

  (* rom_style = "block" *) logic [31:0] text_rom [1600];
  initial $readmemh({MEM_DIR, "/overlay.hex"}, text_rom);

  logic [15:0] a1;
  logic [10:0] ta1;
  logic [4:0]  bit1, bit2, bit3;
  logic [3:0]  lv2, lv3;
  logic        mk2, mk3;
  logic [31:0] tw2, tw3;
  logic        tx4;
  logic [11:0] wf4;
  // flags travelling with the pixel: visible, syncs, waterfall, text, lamp boxes
  typedef struct packed {
    logic de, hs, vs, wf, txt, scan, drone;
  } flag_t;
  localparam flag_t IDLE = '{hs: 1'b1, vs: 1'b1, default: 1'b0};  // syncs are active low
  flag_t f0, f1, f2, f3, f4;
  assign f0 = '{de: x < 10'd640 && y < 10'd480,
                hs: !(x >= 10'd656 && x < 10'd752), vs: !(y >= 10'd490 && y < 10'd492),
                wf: in_wf && {1'b0, r} < shown, txt: in_txt,
                scan:  x >= 10'd376 && x < 10'd472 && y >= 10'd8 && y < 10'd32,
                drone: x >= 10'd480 && x < 10'd576 && y >= 10'd8 && y < 10'd32};

  always_ff @(posedge clk) begin
    if (ce) begin
      a1 <= {top - r, ch}; ta1 <= 11'(line) * 11'd20 + 11'(x[9:5]); bit1 <= ~x[4:0]; f1 <= f0;

      lv2 <= lvl_ram[a1]; mk2 <= mark_ram[a1]; tw2 <= text_rom[ta1]; bit2 <= bit1; f2 <= f1;

      lv3 <= lv2; mk3 <= mk2; tw3 <= tw2; bit3 <= bit2; f3 <= f2;

      wf4 <= mk3 ? COPPER[lv3] : TEAL[lv3]; tx4 <= tw3[bit3]; f4 <= f3;

      vga_de <= f4.de; vga_hsync <= f4.hs; vga_vsync <= f4.vs;
      if (!f4.de)        vga_rgb <= '0;
      else if (f4.scan)  vga_rgb <= tx4 ? (lit ? C_DIM : C_BG) : (lit ? C_PANEL : C_SCAN);
      else if (f4.drone) vga_rgb <= tx4 ? (lit ? C_BG : C_DIM) : (lit ? C_DRONE : C_PANEL);
      else if (f4.wf)    vga_rgb <= wf4;
      else               vga_rgb <= tx4 && f4.txt ? C_TEXT : C_BG;
    end
    if (rst) begin
      f1 <= IDLE; f2 <= IDLE; f3 <= IDLE; f4 <= IDLE;
      vga_de <= 1'b0; vga_hsync <= 1'b1; vga_vsync <= 1'b1; vga_rgb <= '0;
    end
  end

endmodule
