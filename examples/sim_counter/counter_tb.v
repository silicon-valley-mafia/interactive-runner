// Testbench: checks the count after reset and the wrap-around; writes counter.vcd
`timescale 1ns/1ps
module counter_tb;
  reg clk = 0, rst = 1;
  wire [3:0] q;
  integer errors = 0;
  counter dut (.clk(clk), .rst(rst), .q(q));
  always #5 clk = ~clk;
  initial begin
    $dumpfile("counter.vcd");
    $dumpvars(0, counter_tb);
    @(posedge clk); #1 rst = 0;
    if (q !== 4'd0) begin errors = errors + 1; $display("FAIL reset: q=%0d", q); end
    repeat (5) @(posedge clk); #1;
    if (q !== 4'd5) begin errors = errors + 1; $display("FAIL count: q=%0d expected 5", q); end
    repeat (11) @(posedge clk); #1;
    if (q !== 4'd0) begin errors = errors + 1; $display("FAIL wrap: q=%0d expected 0", q); end
    if (errors == 0) $display("PASS counter_tb"); else $display("FAIL counter_tb: %0d errors", errors);
    $finish;
  end
endmodule
