# Triton Spark Server

A high-performance voice synthesis server combining Spark TTS (Text-to-Speech) with RVC (Retrieval-based Voice Conversion) for custom voice generation. The system uses NVIDIA Triton Inference Server for efficient TTS model serving and provides HTTP streaming APIs.

Built as my university qualification project at the University of Latvia, alongside my bachelor thesis on emotion annotation for expressive speech synthesis.

## Overview

This project integrates:
- **Spark TTS** - Fast neural TTS model running on Triton Inference Server
- **RVC (Retrieval-based Voice Conversion)** - Voice cloning and conversion
- **NVIDIA Triton** - High-performance model serving infrastructure
- **FastAPI** - HTTP REST API with SSE streaming support

## Architecture

```
┌─────────────────────────────────────────────────┐
│   Client (HTTP/Browser)                         │
└──────────────────┬──────────────────────────────┘
                   │ HTTP :8003
                   ▼
┌─────────────────────────────────────────────────┐
│  Docker Container (Triton Server Image)         │
│  ┌───────────────────────────────────────────┐  │
│  │  Voice HTTP API (FastAPI)                 │  │
│  │  - SSE streaming                          │  │
│  │  - Sentence splitting                     │  │
│  │  - N parallel RVC workers                 │  │
│  └────┬──────────────────────────────────┬───┘  │
│       │ gRPC :8001                       │       │
│       ▼                                  ▼       │
│  ┌────────────────┐              ┌──────────┐   │
│  │ Triton Server  │              │   RVC    │   │
│  │ (Spark TTS)    │──TTS audio──▶│ Workers  │   │
│  │                │              │ (x2-4)   │   │
│  └────────────────┘              └──────────┘   │
│                                                  │
│  Shared CUDA Context (No GPU fragmentation)     │
└─────────────────────────────────────────────────┘
```

## Features

- **Zero-shot Voice Synthesis** - Generate speech from reference audio without fine-tuning
- **Streaming Support** - SSE and multipart streaming for low-latency responses
- **Multi-Worker Architecture** - Parallel RVC processing for high throughput
- **Flexible F0 Extraction** - RMVPE, Crepe, Harvest, and DIO methods
- **GPU Acceleration** - CUDA-optimized inference pipeline
- **Docker Support** - Unified container deployment

## Requirements

### Hardware
- **GPU**: NVIDIA GPU with CUDA support
  - Minimum: 10GB VRAM
- **RAM**: 16GB+
- **Disk Space**: ~60GB for models and dependencies

### Software
- **Triton Inference Server**: nvcr.io/nvidia/tritonserver:25.02-trtllm-python-py3
- **Python**: 3.12 (inside container)
- **CUDA**: Pre-installed in Triton container

## Quick Start

For the fastest setup, use the Google Colab notebook:

**[Open the notebook in Colab](https://colab.research.google.com/github/VSlobolinskyi/triton-spark-server/blob/main/colab/triton_spark_rvc_unified.ipynb)** ([view the file](colab/triton_spark_rvc_unified.ipynb))

The notebook generates an API key for the server and, in cell 4.4, prints a link that opens [Chirp](https://chirp-voice-app.web.app) with the server's address and key filled in.

To protect a server you start yourself, set `VOICE_API_KEY`: every request except `GET /health` must then send it in the `X-API-Key` header. Without the variable the server is open.

1. Select GPU runtime (T4 minimum, 10GB VRAM)
2. Run cells sequentially (for api run up to section 4, stopping before section 5)
3. API will be available on port 8003

The notebook handles all setup automatically, including:
- Container configuration
- Dependency installation
- TensorRT engine building
- Model downloads

## Installation (Local/Production)

### 1. Clone Repository

```bash
git clone https://github.com/VSlobolinskyi/triton-spark-server.git
cd triton-spark-server
```

### 2. Download RVC Voice Model

```bash
# Example: Download SilverWolf voice model
docker run --gpus all -it --rm \
  -v $(pwd):/workspace \
  -e PYTHONPATH=/workspace \
  nvcr.io/nvidia/tritonserver:25.02-trtllm-python-py3 \
  /bin/bash -c "cd /workspace && \
  python3 tools/download_all_assets.py \
    --rvc-model 'https://huggingface.co/Jammings36/SilverWolfEN/resolve/30e2ea082bf2f241f8324f195980e89a274c20f9/SilverWolf.zip' \
    --rvc-model-sha256 6876fdf24625d4d62d4cfdd83fe5c7e78a9fa7667ac45a3598141c6a94b2e957"
```

**Important**: Verify the model includes both files:
- `.pth` file (voice weights) → `assets/weights/`
- `.index` file (quality enhancement) → `logs/` **← REQUIRED for good quality**

```bash
ls -la assets/weights/*.pth
ls -la logs/*.index
```

### 3. Start Server

See the Colab notebook [Section 4.1](colab/triton_spark_rvc_unified.ipynb) for complete startup commands.

## API Reference

### Endpoints

**Voice Synthesis:**
- `POST /synthesize/sse` - SSE streaming (recommended for web)
- `POST /synthesize/stream` - Multipart streaming
- `POST /tts` - TTS only (no RVC)
- `POST /rvc` - RVC only (audio conversion)

**Monitoring:**
- `GET /health` - Health check
- `GET /status` - Detailed server status

### Example: SSE Streaming

```bash
curl -X POST "http://localhost:8003/synthesize/sse" \
  -F "text=Hello! This is a test of the voice synthesis system." \
  -F "reference_audio=@reference.wav" \
  -F "pitch_shift=0" \
  -F "f0_method=rmvpe" \
  -F "index_rate=1.0"
```

### Reference Audio Requirements

**All synthesis requests require reference audio** - a 3-10 second sample:

- **Format**: WAV, 16kHz mono (auto-resampled)
- **Quality**: Clean speech, minimal background noise
- **Content**: Natural speaking voice (not singing)
- **Optional**: Include `reference_text` (transcript) for better prosody

## Configuration

### RVC Parameters

| Parameter | Range | Default | Description |
|-----------|-------|---------|-------------|
| `pitch_shift` | -12 to +12 | 0 | Pitch adjustment in semitones |
| `f0_method` | rmvpe/crepe/harvest/dio | rmvpe | Pitch extraction method |
| `index_rate` | 0.0 to 1.0 | 1.0 | Voice quality (1.0 = max) |
| `filter_radius` | 0 to 7 | 3 | Pitch smoothing (3-5 recommended) |
| `rms_mix_rate` | 0.0 to 1.0 | 0.0 | Volume envelope (0.0 for TTS) |
| `protect` | 0.0 to 0.5 | 0.33 | Consonant protection |

### F0 Extraction Methods

| Method | Speed | Quality | GPU | Notes |
|--------|-------|---------|-----|-------|
| RMVPE | Fast | Excellent | Yes | **Recommended** - best balance |
| Crepe | Slow | Excellent | Yes | Highest quality |
| Harvest | Medium | Good | No | CPU fallback |
| DIO | Fast | Fair | No | Lightweight |

### Environment Variables

Required for server startup:

```bash
export RVC_MODEL="SilverWolf_e300_s6600.pth"
export RVC_WORKERS=2  # 2 for 16GB VRAM
export API_PORT=8003
export rmvpe_root=/workspace/assets/rmvpe
export hubert_base_path=/workspace/assets/hubert/hubert_base.pt
export weight_root=/workspace/assets/weights
export index_root=/workspace/logs
```

## Testing

### Health Check

```bash
# Check service status
curl http://localhost:8003/health

# Expected response:
# {
#   "healthy": true,
#   "status": "ready",
#   "tts_ready": true,
#   "rvc_ready": true
# }
```

### Test Synthesis

```bash
# Quick test
curl -X POST "http://localhost:8003/tts" \
  -F "text=This is a test." \
  -F "reference_audio=@reference.wav" \
  -o output.wav

# Monitor GPU usage
nvidia-smi -l 1
```

### Integration Tests

Run tests inside the container:

```bash
docker exec -it voice_server /bin/bash -c "cd /workspace && python tests/test_tts.py"
docker exec -it voice_server /bin/bash -c "cd /workspace && python tests/test_rvc.py"
docker exec -it voice_server /bin/bash -c "cd /workspace && python tests/test_pipeline.py"
```

## Troubleshooting

### Common Issues

**Service not starting:**
- Wait ~150 seconds for TensorRT engine build (first run only)
- Check logs: `docker logs voice_server`
- Verify GPU is available: `nvidia-smi`

**Poor voice quality:**
- **Check `.index` file exists** (most common issue!)
- Set `index_rate=1.0`
- Use `f0_method=rmvpe`
- Verify reference audio is clean

**CUDA out of memory:**
- Reduce `RVC_WORKERS` to 1
- Restart container: `docker restart voice_server`
- Check GPU memory: `nvidia-smi`

**No .index file warning:**
```bash
# The .index file is REQUIRED for production quality
ls -la logs/*.index  # Should show your .index file

# If missing, get it from your RVC model source
# Place it in logs/ directory
```

### Getting Help

1. **Check the Colab Notebook**: [colab/triton_spark_rvc_unified.ipynb](colab/triton_spark_rvc_unified.ipynb)
   - Complete working example
   - Step-by-step troubleshooting
   - Benchmark results

2. **Check Logs**:
   ```bash
   docker logs voice_server
   tail -f services_log.txt
   ```

3. **Monitor Resources**:
   ```bash
   nvidia-smi -l 1
   docker stats voice_server
   ```

## Performance

### Optimization Tips

- **GPU Memory**: Use 1-2 workers for 16GB VRAM
- **Latency**: Use `f0_method=pm` for faster (lower quality) processing
- **Quality**: Always ensure `.index` file is present
- **Streaming**: Use SSE endpoint for web applications

### Known Limitations

- First request takes ~150s (TensorRT engine build)
- Streaming has sentence-level latency (not word-level)
- Reference audio quality directly affects output
- GPU memory usage scales with worker count

## Project Structure

```
triton-spark-server/
├── rvc/                      # RVC voice conversion
│   ├── api/                  # FastAPI HTTP server
│   ├── infer/                # Inference engine
│   └── server/               # RVC server
├── triton/                   # Triton Inference Server config
│   ├── model_repo/           # TTS models
│   └── run.sh                # Build TensorRT engine
├── sparktts/                 # Spark TTS implementation
├── tools/                    # Download & management scripts
├── scripts/                  # Deployment scripts
├── tests/                    # Integration tests
├── colab/                    # Google Colab notebook
└── assets/                   # Downloaded models
    ├── hubert/               # HuBERT model
    ├── rmvpe/                # RMVPE pitch extraction
    └── weights/              # RVC voice models
```

## License & Credits

### License
- **This project's own code:** Apache License 2.0 ([LICENSE](LICENSE)).
- **`sparktts/`** and the Triton model repository in **`triton/`** are adapted from
  [Spark-TTS](https://github.com/SparkAudio/Spark-TTS) (its `runtime/triton_trtllm`), Apache License 2.0
  ([sparktts/LICENSE](sparktts/LICENSE)).
- **`rvc/`** includes inference code adapted from
  [Retrieval-based-Voice-Conversion-WebUI](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI),
  MIT License ([rvc/LICENSE](rvc/LICENSE)).
- **Model weights** are not included; they are downloaded at run time and keep their own licences. Check each model
  card on Hugging Face (Spark-TTS-0.5B, the RVC assets, your voice model) before any use beyond personal research.

### Credits
- **Spark TTS** (SparkAudio) - High-quality neural TTS model
- **RVC** (RVC-Project) - Retrieval-based voice conversion
- **NVIDIA Triton** - Inference server infrastructure

**For complete setup instructions and examples, see the [Colab notebook](colab/triton_spark_rvc_unified.ipynb).**
