// 10-bit SAR controller for a binary-weighted bottom-plate-sampled CDAC.
//
// Timing (one conversion = 2 + N clock cycles):
//   S_SAMPLE : sample = 1 (Vin on all bottom plates, top plate at VCM)
//   S_CONV   : N cycles, MSB first. On each cycle the trial bit is set,
//              the comparator is evaluated at the end of the cycle, and the
//              bit is kept if cmp_keep = 1 (V(x) < VCM, i.e. DAC <= Vin).
//   S_DONE   : dout valid, eoc pulse.
//
// Bottom-plate control outputs per bit:  ref_en[i]=1 -> VREF, gnd_en[i]=1 -> GND.
// They are never both 1, and both are 0 while sampling (Vin TG on).
`timescale 1ns/1ps
module sar_logic #(parameter N = 10) (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         start,      // level: convert continuously while high
    input  wire         cmp_keep,   // comparator: 1 = keep current trial bit
    output reg          sample,     // bottom-plate Vin switches
    output reg          sample_top, // top-plate VCM switch (opens first)
    output wire [N-1:0] ref_en,
    output wire [N-1:0] gnd_en,
    output reg  [N-1:0] dout,
    output reg          eoc
);
    localparam S_IDLE = 2'd0, S_SAMPLE = 2'd1, S_CONV = 2'd2, S_DONE = 2'd3;
    reg [1:0]   state;
    reg [N-1:0] ring;   // one-hot pointer to the bit under test
    reg [N-1:0] code;   // decided bits + current trial bit

    wire conv = (state == S_CONV);
    assign ref_en = conv ? code  : {N{1'b0}};
    assign gnd_en = conv ? ~code : {N{1'b0}};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE; ring <= 0; code <= 0; dout <= 0; eoc <= 1'b0;
            sample <= 1'b0; sample_top <= 1'b0;
        end else begin
            eoc <= 1'b0;
            case (state)
                S_IDLE: if (start) begin
                    state <= S_SAMPLE; sample <= 1'b1; sample_top <= 1'b1;
                    // load the MSB trial already while sampling, so that code
                    // is stable when conv rises: ref_en/gnd_en cannot glitch
                    ring  <= {1'b1, {N-1{1'b0}}};
                    code  <= {1'b1, {N-1{1'b0}}};
                end
                S_SAMPLE: begin
                    // top plate opens one cycle-phase before bottom plates are
                    // switched: modelled here by deasserting both at the same
                    // edge; the analog front end adds the ~1 ns skew.
                    sample <= 1'b0; sample_top <= 1'b0;
                    state  <= S_CONV;
                end
                S_CONV: begin
                    // resolve current bit, then move trial to next bit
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
                        state <= S_SAMPLE; sample <= 1'b1; sample_top <= 1'b1;
                        ring  <= {1'b1, {N-1{1'b0}}};
                        code  <= {1'b1, {N-1{1'b0}}};
                    end else
                        state <= S_IDLE;
                end
            endcase
        end
    end
endmodule
