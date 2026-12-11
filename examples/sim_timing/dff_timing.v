// Timing-check probe (docs/SIM.md "Timing checks"): d changes 1 ns before the clock edge, but the
// specify block asks for 2 ns setup, so a simulator that enforces timing checks must report a violation.
`timescale 1ns/1ps
module dff_t (input d, input clk, output reg q);
  always @(posedge clk) q <= d;
  specify
    $setup(d, posedge clk, 2);
    $hold(posedge clk, d, 1);
  endspecify
endmodule

module timing_tb;
  reg d = 0, clk = 0;
  wire q;
  dff_t u (.d(d), .clk(clk), .q(q));
  initial begin
    #10 d = 1;
    #1 clk = 1;
    #10 $display("DONE q=%b", q);
    $finish;
  end
endmodule
