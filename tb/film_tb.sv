// Townes Brown-Tomas
// Plays a file of ADC samples into sentinel_top, one per clock, and writes every picture that
// leaves the VGA port as text (one line of 640 3-digit hex colours per scan line).
// Run by scripts/film_fpga.py in Vivado's simulator.
`timescale 1ns / 1ps

module film_tb;
  logic        clk = 0, rst = 1, valid = 0, hs, vs, de, alert, fault;
  logic [23:0] data, word;
  logic [11:0] rgb;
  int          fin, fout, left = 0, n = 0;
  logic        de_q = 0;

  always #5 clk = ~clk;

  sentinel_top #(.MEM_DIR("mem"), .CE_DIV(1)) dut (
    .clk, .rst, .s_axis_tvalid(valid), .s_axis_tready(), .s_axis_tdata(data),
    .vga_hsync(hs), .vga_vsync(vs), .vga_de(de), .vga_rgb(rgb), .alert, .fault
  );

  always @(posedge clk) begin
    if (de && !rst) $fwrite(fout, "%03x", rgb);
    if (de_q && !de) $fwrite(fout, "\n");
    de_q <= de;
    if (alert) $display("ALERT after %0d samples", n);
  end

  initial begin
    fin  = $fopen("samples.bin", "rb");
    fout = $fopen("film.txt", "w");
    if (fin == 0 || fout == 0) $fatal(1, "cannot open files");
    repeat (4) @(posedge clk);
    rst <= 0;
    while ($fread(word, fin) == 3) begin
      valid <= 1; data <= word; n++;
      @(posedge clk);
    end
    valid <= 0;
    repeat (50000) @(posedge clk);       // let the last bursts be reported
    repeat (3) @(negedge vs);            // at least two whole pictures of the final state
    if (fault) $fatal(1, "hardware limit exceeded");
    $display("FILM DONE after %0d samples", n);
    $fclose(fout);
    $finish;
  end
endmodule
