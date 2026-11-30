// Testbench: SAR logic + real-valued CDAC/comparator model (with optional
// capacitor mismatch). Sweeps every code and checks output == ideal.
`timescale 1ns/1ps
module tb_sar_logic;
    localparam N = 10;
    localparam real VREF = 1.8;
    reg clk = 0, rst_n = 0, start = 0;
    always #10 clk = ~clk;      // 50 MHz

    wire sn, sp, tn, tp, gn_dum, comp_clk, eoc;
    wire [N-1:0] rp_n, gn, dout;
    wire [N-1:0] ref_en = ~rp_n;      // bottom plate -> VREF
    wire sample = sn;
    reg  cmp_keep;

    sar_logic #(.N(N)) dut (.clk(clk), .rst_n(rst_n), .start(start), .cmp_keep(cmp_keep),
        .sn(sn), .sp(sp), .tn(tn), .tp(tp), .rp_n(rp_n), .gn(gn), .gn_dum(gn_dum),
        .comp_clk(comp_clk), .dout(dout), .eoc(eoc));

    // ---- behavioural CDAC: binary weights, top-plate voltage ----------------
    real vin, vin_held = 0.0, cap [0:N-1], ctot;
    integer i;
    function automatic real cdac_vx(input [N-1:0] en);
        real q; integer k;
        begin
            q = 0.0;
            for (k = 0; k < N; k = k + 1) if (en[k]) q = q + cap[k] * VREF;
            cdac_vx = 0.9 - vin_held + q / ctot;            // VCM - Vin + DAC
        end
    endfunction

    always @(negedge sample) vin_held = vin;             // bottom-plate sampling
    always @(ref_en or vin_held) cmp_keep = (cdac_vx(ref_en) < 0.9);

    // ---- stimulus ------------------------------------------------------------
    integer code, errors = 0, checked = 0;
    initial begin
        for (i = 0; i < N; i = i + 1) cap[i] = 1.0 * (1 << i);
        ctot = 1024.0;                                   // incl. dummy unit
        // sanity: ref_en & gnd_en never overlap
        #25 rst_n = 1;
        for (code = 0; code < (1 << N); code = code + 1) begin
            vin = (code + 0.5) * VREF / (1 << N);
            start = 1;
            @(posedge eoc);
            start = 0;
            checked = checked + 1;
            if (dout !== code) begin
                errors = errors + 1;
                if (errors < 10) $display("ERROR vin=%f expected %0d got %0d", vin, code, dout);
            end
            @(negedge clk);
        end
        $display("SAR logic test: %0d codes checked, %0d errors -> %s",
                 checked, errors, errors == 0 ? "PASS" : "FAIL");
        $finish;
    end

    // ---- analog-interface rules ------------------------------------------
    always @(posedge clk or negedge clk) begin
        #1;   // let combinational outputs settle
        if (|(~rp_n & gn)) begin
            $display("ERROR: VREF and GND switch on together at %t", $time); errors = errors + 1;
        end
        if (sn && (|(~rp_n) || |gn)) begin
            $display("ERROR: VREF/GND switch on while sampling at %t", $time); errors = errors + 1;
        end
        if ((sp !== ~sn) || (tp !== ~tn)) begin
            $display("ERROR: TG gates not complementary at %t", $time); errors = errors + 1;
        end
    end
    // bottom-plate sampling: top plate must open before the bottom plates
    always @(negedge sn) if (tn) begin
        $display("ERROR: bottom plates released before top plate at %t", $time); errors = errors + 1;
    end

    initial begin
        $dumpfile("sar_logic.vcd");
        $dumpvars(0, tb_sar_logic);
        #1000000; $display("TIMEOUT"); $finish;
    end
endmodule
