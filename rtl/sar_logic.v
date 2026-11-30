// 10-bit SAR controller for a binary-weighted, bottom-plate-sampled CDAC.
//
// Conversion = 2 sample cycles + N bit cycles + 1 done cycle (13 clocks).
//
//   S_SAMPLE (2 cycles) : sample = 1 (Vin on all bottom plates), sample_top = 1
//                         (top plate at VCM). sample_top falls at the clk
//                         NEGEDGE of the last sample cycle, i.e. half a cycle
//                         before the bottom plates are released
//                         -> bottom-plate sampling.
//   S_CONV   (N cycles) : MSB first. At each posedge the trial bit is applied;
//                         the DAC settles during clk high, the comparator
//                         evaluates while clk is low (comp_clk = conv & ~clk)
//                         and its latched decision is taken at the next posedge.
//   S_DONE              : dout valid, eoc pulse.
//
// Analog interface (directly drives the CDAC switch gates):
//   sn/sp   : Vin transmission gate (sp = ~sn)
//   tn/tp   : top-plate transmission gate (tp = ~tn)
//   rp_n[i] : VREF pmos gate, active low   (bottom plate i -> VREF)
//   gn[i]   : GND nmos gate                 (bottom plate i -> GND)
//   gn_dum  : GND nmos gate of the dummy unit cap
// rp_n/gn are never both active; both are inactive while sampling.
`timescale 1ns/1ps
module sar_logic #(parameter N = 10) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         start,      // level: convert continuously while high
    input  wire         cmp_keep,   // comparator q: 1 = V(x) < VCM -> keep trial bit
    output wire         sn, sp,
    output wire         tn, tp,
    output wire [N-1:0] rp_n,
    output wire [N-1:0] gn,
    output wire         gn_dum,
    output wire         comp_clk,
    output reg  [N-1:0] dout,
    output reg          eoc
);
    localparam S_IDLE = 2'd0, S_SAMPLE = 2'd1, S_CONV = 2'd2, S_DONE = 2'd3;
    reg [1:0]   state;
    reg         scnt;           // sample-cycle counter (2 cycles)
    reg [N-1:0] ring;           // one-hot pointer to the bit under test
    reg [N-1:0] code;           // decided bits + current trial bit
    reg         sample;
    reg         sample_top;     // updated on the falling edge

    wire conv = (state == S_CONV);
    assign sn = sample;
    assign sp = ~sample;
    assign tn = sample_top;
    assign tp = ~sample_top;
    assign rp_n   = ~(conv ? code : {N{1'b0}});
    assign gn     =  (conv ? ~code : {N{1'b0}});
    assign gn_dum = conv;
    assign comp_clk = conv & ~clk;

    // top plate: follows `sample`, but opens half a cycle early
    always @(negedge clk or negedge rst_n) begin
        if (!rst_n) sample_top <= 1'b0;
        else        sample_top <= sample & ~(state == S_SAMPLE && scnt);
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE; scnt <= 1'b0; ring <= 0; code <= 0;
            dout <= 0; eoc <= 1'b0; sample <= 1'b0;
        end else begin
            eoc <= 1'b0;
            case (state)
                S_IDLE: if (start) begin
                    state <= S_SAMPLE; sample <= 1'b1; scnt <= 1'b0;
                    // MSB trial is loaded while sampling: `code` is already
                    // stable when conv rises -> rp_n/gn cannot glitch
                    ring  <= {1'b1, {N-1{1'b0}}};
                    code  <= {1'b1, {N-1{1'b0}}};
                end
                S_SAMPLE: begin
                    scnt <= 1'b1;
                    if (scnt) begin
                        sample <= 1'b0;
                        state  <= S_CONV;
                    end
                end
                S_CONV: begin
                    // resolve current bit, then move the trial to the next bit
                    code <= (cmp_keep ? code : (code & ~ring)) | (ring >> 1);
                    ring <= ring >> 1;
                    if (ring[0]) begin
                        dout  <= cmp_keep ? code : (code & ~ring);
                        state <= S_DONE;
                    end
                end
                S_DONE: begin
                    eoc <= 1'b1;
                    if (start) begin
                        state <= S_SAMPLE; sample <= 1'b1; scnt <= 1'b0;
                        ring  <= {1'b1, {N-1{1'b0}}};
                        code  <= {1'b1, {N-1{1'b0}}};
                    end else
                        state <= S_IDLE;
                end
            endcase
        end
    end
endmodule
