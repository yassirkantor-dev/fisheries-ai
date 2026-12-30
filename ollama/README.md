# Ollama configuration

Recommended primary model for this PC: `qwen3.5:4b` (Q4 quantization distributed by Ollama). It is a meaningful upgrade from qwen2.5:3b while keeping more headroom on 8 GB VRAM / 16 GB RAM. `qwen3.5:9b` is an optional quality test, not the default: its published Ollama package is about 6.6–7.6 GB before runtime/KV-cache overhead and may spill into system RAM or run slowly.

PowerShell (native Windows Ollama):

```powershell
ollama pull qwen3.5:4b
ollama pull nomic-embed-text
ollama create fisheries-analyst -f .\ollama\Modelfile
ollama run fisheries-analyst
```

Set a moderate context for this machine. The Modelfile sets 8192. Avoid 32K/128K contexts on 16 GB RAM for this setup.

Test the local API:

```powershell
$body = @{ model='fisheries-analyst'; messages=@(@{role='user';content='Jelaskan perbedaan data resmi, data Kaggle, dan proyeksi.'}); stream=$false; options=@{num_ctx=8192} } | ConvertTo-Json -Depth 8
Invoke-RestMethod -Uri 'http://localhost:11434/api/chat' -Method Post -ContentType 'application/json' -Body $body
```

Docker containers (n8n) should call Ollama using `http://host.docker.internal:11434`, not localhost. Keep Ollama bound to its default local interface unless remote access is deliberately secured. Do not expose port 11434 to the public internet.

AMD: Ollama for Windows supports AMD through a compatible ROCm/HIP stack or Vulkan-capable driver. Start with the default Windows Ollama Vulkan path; verify GPU usage with `ollama ps` and Task Manager. If GPU acceleration is unstable, use CPU fallback rather than forcing unsupported ROCm settings.
