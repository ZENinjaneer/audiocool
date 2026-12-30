# Run AudioCool Desktop on your computer

This page gets AudioCool Desktop running on your own computer, with your phone reaching it over
your Wi-Fi. The web UI opens on that computer alone; for others, read
[Host AudioCool Desktop on a server](hosting.md).

```mermaid
flowchart TD
    phone["The phone app, on the same Wi-Fi"] -->|"LAN address, port 8765 and pairing code;<br>through the Windows firewall, on WSL2 only"| server["AudioCool Desktop"]
    browser["The browser on this computer"] -->|"localhost:8765"| server
```

## What you need

- Linux, or Windows with WSL2, with bash and Python 3.12 (or [uv](https://docs.astral.sh/uv/),
  which brings its own Python).
- An NVIDIA GPU for the best speech model; without one, it transcribes on the CPU.
- A few GB for PyTorch and about 6 GB for the default model.

## Start it

1. Start the server:

   ```sh
   cd desktop
   ./run.sh
   ```

   The first run makes `desktop/.venv`, installs PyTorch (for CUDA 12.8 where there is an NVIDIA
   GPU) and downloads the default model into `desktop/.cache/huggingface`.

2. Wait for the banner:

   ```text
   ────────────────────────────────────────────────────────────────
     AudioCool Desktop 1.1.0
   ────────────────────────────────────────────────────────────────
     Web UI (this computer):   http://localhost:8765/
     Phone URL (same Wi-Fi):   http://192.168.1.20:8765
     Pairing code:             ABCD2345
     Library:                  /home/you/AudioCool Library
     GPU:                      NVIDIA GeForce RTX 4090 (CUDA)
     Default model:            Qwen3-ASR 1.7B
     Live text (recording):    Qwen3-ASR 1.7B (GPU)
     Summaries for the phone:  Gemma 4 26B (ready)
   ────────────────────────────────────────────────────────────────
   ```

3. Open `http://localhost:8765/`. It opens on **Record** ([recording.md](recording.md)).

4. For the phone, open **Pair** and scan its QR code, or type the address and the code. If it
   can't connect, open the Windows firewall (WSL2 only, below), then
   [check that it reaches the server](#check-that-the-phone-can-reach-it).

Ctrl+C stops the server; queued jobs, and a recording that was streaming in, go on at the next
start. The options (`--library DIR`; `--port`, though the phone expects 8765) are on
[settings.md](settings.md). **New code…** on Pair makes a new pairing code; phones paired with the
old one pair again.

## Let the phone in through the Windows firewall

With WSL2's `networkingMode=mirrored`, two firewalls stand before the server: Windows Defender
Firewall and the Hyper-V firewall of WSL. The Pair page shows these commands too. In **PowerShell
as Administrator**:

```powershell
# Windows Defender Firewall
New-NetFirewallRule -DisplayName "AudioCool Desktop" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow

# Hyper-V firewall for WSL ({40E0AC32-...} is WSL's VM creator id)
New-NetFirewallHyperVRule -Name "AudioCool-Desktop" -DisplayName "AudioCool Desktop (WSL)" -Direction Inbound `
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8765
```

To undo:

```powershell
Remove-NetFirewallRule -DisplayName "AudioCool Desktop"
Remove-NetFirewallHyperVRule -Name "AudioCool-Desktop"
```

<details><summary>Narrower, or wider</summary>

- Add `-Profile Private` to the first rule to allow it on private networks only (then Windows must
  treat your Wi-Fi as a private network).
- Or, instead of the second rule, allow all inbound connections to WSL:

  ```powershell
  Set-NetFirewallHyperVVMSetting -Name '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -DefaultInboundAction Allow
  ```

</details>

## Check that the phone can reach it

Open `http://<PC address>:8765/api/v1/ping` in the phone's browser. The answer
`{"error":"missing or wrong pairing code"}` means it reaches the server.

<details><summary>If it doesn't</summary>

- The phone must be on the PC's network, not a guest network that keeps devices apart.
- The banner's phone address is the LAN address the server found. Where it is wrong, or there is
  none (Pair says "No LAN address found"), set `AUDIOCOOL_LAN_IPS` ([settings.md](settings.md)).

</details>

## Add summaries

The optional summary model writes recaps and the phone's summaries: see
[recap.md](recap.md#what-you-need).

## See also

- [Settings reference](settings.md): every option and setting, and where files are kept.
- [Record a meeting in the browser](recording.md), [The speech models](models.md),
  [What AudioCool Desktop does not do](limitations.md).
