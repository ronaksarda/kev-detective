"""Generate realistic QNX 8.0 traceprinter traces for instant demos and testing."""

from __future__ import annotations


def generate_clean_trace() -> str:
    """Return a clean QNX 8.0 trace with proper priority inheritance and healthy APS budgets."""
    lines = [
        "# QNX 8.0 traceprinter clean baseline",
        "t:0x00000000 CPU:00 SYSTEM :APS_NAME part:0 name:System",
        "t:0x00000010 CPU:00 SYSTEM :APS_NAME part:1 name:SafetyCtrl",
        "t:0x00000020 CPU:00 SYSTEM :APS_NEW_BUDGET part:1 budget:70 critical_us:10000",
        "t:0x00000100 CPU:00 THREAD :THCREATE pid:101 tid:1 prio:20 part:0 name:telemetry_srv",
        "t:0x00000200 CPU:00 THREAD :THCREATE pid:201 tid:1 prio:63 part:1 name:brake_ctrl",
        "t:0x00001000 CPU:00 THREAD :THRUNNING pid:201 tid:1 prio:63 part:1",
        "t:0x00001100 CPU:00 COMM   :SND_MESSAGE pid:201 tid:1 rcvid:0x01 server_pid:101",
        "t:0x00001150 CPU:00 THREAD :THRUNNING pid:101 tid:1 prio:63 part:0",
        "t:0x00001300 CPU:00 COMM   :REPLY_MESSAGE pid:101 tid:1 rcvid:0x01 client_pid:201",
        "t:0x00001350 CPU:00 THREAD :THRUNNING pid:201 tid:1 prio:63 part:1",
        "t:0x00002000 CPU:01 THREAD :THRUNNING pid:101 tid:1 prio:20 part:0",
    ]
    return "\n".join(lines) + "\n"


def generate_buggy_trace() -> str:
    """Return a realistic QNX 8.0 trace exhibiting Priority Inversion, APS Bankruptcy, and IPC spikes."""
    lines = [
        "# QNX 8.0 traceprinter automotive/robotics anomaly demo",
        "t:0x00000000 CPU:00 SYSTEM :APS_NAME part:0 name:System",
        "t:0x00000010 CPU:00 SYSTEM :APS_NAME part:1 name:SafetyCtrl",
        "t:0x00000020 CPU:00 SYSTEM :APS_NAME part:2 name:Infotainment",
        "t:0x00000030 CPU:00 SYSTEM :APS_NEW_BUDGET part:1 budget:55 critical_us:5000",
        "t:0x00000100 CPU:00 THREAD :THCREATE pid:100 tid:1 prio:10 part:0 name:logger_srv",
        "t:0x00000120 CPU:00 THREAD :THCREATE pid:200 tid:1 prio:63 part:1 name:lidar_fusion",
        "t:0x00000140 CPU:01 THREAD :THCREATE pid:300 tid:1 prio:25 part:2 name:media_decoder",
        "t:0x00000160 CPU:01 THREAD :THCREATE pid:400 tid:1 prio:50 part:1 name:can_rx_driver",
        "t:0x00000800 CPU:00 THREAD :THRUNNING pid:100 tid:1 prio:10 part:0",
        "t:0x00001000 CPU:01 THREAD :THRUNNING pid:300 tid:1 prio:25 part:2",
        "t:0x00001800 CPU:00 INT    :INT_ENTR irq:14",
        "t:0x00001850 CPU:00 INT    :INT_EXIT irq:14",
        "t:0x00002000 CPU:00 THREAD :THRUNNING pid:200 tid:1 prio:63 part:1",
        "t:0x00002200 CPU:00 COMM   :SND_MESSAGE pid:200 tid:1 rcvid:0x42 server_pid:100",
        "t:0x00002220 CPU:00 THREAD :THSEND pid:200 tid:1 prio:63 part:1",
        "t:0x00002500 CPU:00 THREAD :THRUNNING pid:100 tid:1 prio:10 part:0",
        "t:0x00004000 CPU:01 THREAD :THRUNNING pid:400 tid:1 prio:50 part:1",
        "t:0x00004200 CPU:01 COMM   :SND_MESSAGE pid:400 tid:1 rcvid:0x43 server_pid:100",
        "t:0x00006200 CPU:00 SYSTEM :APS_BANKRUPTCY part:1 critical_us:5400",
        "t:0x00008500 CPU:00 COMM   :REPLY_MESSAGE pid:100 tid:1 rcvid:0x42 client_pid:200",
        "t:0x00008600 CPU:00 THREAD :THRUNNING pid:200 tid:1 prio:63 part:1",
        "t:0x00009000 CPU:01 COMM   :REPLY_MESSAGE pid:100 tid:1 rcvid:0x43 client_pid:400",
        "t:0x00009100 CPU:01 THREAD :THRUNNING pid:400 tid:1 prio:50 part:1",
    ]
    return "\n".join(lines) + "\n"
