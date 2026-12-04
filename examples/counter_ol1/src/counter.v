// Small self-test design for the OpenLane workflow: 16-bit up/down counter with load and terminal count.
module counter #(parameter WIDTH = 16) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             en,
    input  wire             up,
    input  wire             load,
    input  wire [WIDTH-1:0] din,
    output reg  [WIDTH-1:0] q,
    output wire             tc
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n)      q <= {WIDTH{1'b0}};
        else if (load)   q <= din;
        else if (en)     q <= up ? q + 1'b1 : q - 1'b1;
    end
    assign tc = up ? (q == {WIDTH{1'b1}}) : (q == {WIDTH{1'b0}});
endmodule
