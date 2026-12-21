# Groq LLM Integration for NetSage AI

This document explains how to use Groq as your LLM provider for NetSage AI network diagnostics.

## Why Groq?

- ⚡ **10-50x faster inference** than OpenAI GPT-4
- 🧠 **Strong reasoning** with currently supported Groq models
- 💰 **Cost-effective** compared to enterprise LLM providers
- 🔌 **OpenAI-compatible API** (easy drop-in replacement)

## Setup

### 1. Get a Groq API Key

1. Visit [console.groq.com](https://console.groq.com)
2. Sign up or log in
3. Create an API key from the dashboard
4. Copy the key to your clipboard

### 2. Configure Your Environment

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Update your `.env` file:

```env
# Use Groq as your LLM provider
LLM_PROVIDER=groq
GROQ_API_KEY=your_actual_groq_api_key_here

# Choose a model (optional, defaults to llama-3.3-70b-versatile)
GROQ_MODEL=llama-3.3-70b-versatile

# Adjust temperature if needed (0.0 = deterministic, 1.0 = creative)
LLM_TEMPERATURE=0.2
```

## Model Selection for NetSage

### Default: **Llama 3.3 70B Versatile**
```env
GROQ_MODEL=llama-3.3-70b-versatile
```
This model is listed in Groq's production model catalog. Model access and
availability can change; confirm the model ID in
[Groq's current model list](https://console.groq.com/docs/models) and use a
model enabled for your account.

Groq JSON Object Mode is best-effort. The client requests strict JSON Schema
output automatically for `openai/gpt-oss-20b` and `openai/gpt-oss-120b`; use
one only if it is available to your account. For other models, a
`json_validate_failed` response triggers one corrective retry at temperature
0, falling back to JSON Object Mode if strict schema output failed. This can
incur an additional inference charge; diagnosis schema validation still runs
locally before a result is accepted.

## Code Usage Examples

### Using Groq in Python

```python
from netsage_ai.src.ai.diagnoser import create_llm_client, StructuredDiagnoser

# Option 1: Create client via factory function (reads env vars)
llm_client = create_llm_client(provider="groq")
diagnoser = StructuredDiagnoser(llm_client=llm_client)

# Option 2: Explicit parameters
llm_client = create_llm_client(
    provider="groq",
    api_key="your_groq_api_key",
    model="llama-3.3-70b-versatile"
)
diagnoser = StructuredDiagnoser(llm_client=llm_client)

# Option 3: Direct instantiation
from netsage_ai.src.ai.diagnoser import GroqLLMClient

groq_client = GroqLLMClient(
    api_key="your_groq_api_key",
    model="llama-3.3-70b-versatile"
)
diagnoser = StructuredDiagnoser(llm_client=groq_client)
```

### Running Orchestrator with Groq

```bash
# Uses LLM_PROVIDER from .env (should be "groq")
python src/orchestrator.py --case C001

# Override via environment variable
LLM_PROVIDER=groq python src/orchestrator.py --case C001
```

## Switching Back to OpenAI

Simply update `.env`:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=your_openai_key_here
LLM_MODEL=gpt-4
LLM_API_BASE=https://api.openai.com/v1
```

Or use mock for testing:

```env
LLM_PROVIDER=mock
```

## Troubleshooting

### "Set GROQ_API_KEY before using GroqLLMClient"

- Verify `GROQ_API_KEY` is set in `.env`
- Check you have loaded `.env` in your terminal session
- Restart your Python interpreter

### Groq API Returns 429 (Rate Limited)

- Groq free tier has rate limits (~30 requests/minute)
- Wait a few seconds before retrying
- Consider upgrading your Groq plan for production use

### JSON Parsing Fails

- Groq models generally support JSON output, but Mixtral is less reliable
- Use Llama 3.1 405B or 70B for consistent JSON
- Check the raw response in debug logs

### Very Slow Responses

- Llama 3.1 405B is slower but more accurate (~10-20s)
- Switch to Llama 3.1 70B for faster results (~2-5s)
- Check your internet connection to Groq's API

## Performance Comparison

| Model | Speed | Quality | JSON Reliability | Recommended |
|-------|-------|---------|------------------|------------|
| Llama 3.1 405B | Medium (10-20s) | Excellent | Very High | ✅ YES |
| Llama 3.1 70B | Fast (2-5s) | Good | High | ✅ Alternative |
| Mixtral 8x7B | Very Fast (<1s) | Fair | Medium | ❌ No |
| GPT-4 (OpenAI) | Slow (5-10s) | Excellent | Very High | Legacy |

## Cost Comparison (as of 2026)

- **Groq**: Free tier + paid ($0.25-1.00 per 1M tokens)
- **OpenAI GPT-4**: $0.03-0.06 per 1K tokens
- **OpenAI GPT-4 Turbo**: $0.01-0.03 per 1K tokens

For NetSage diagnostics, Groq is typically 3-5x cheaper than GPT-4.

## Groq Documentation

- API Docs: https://console.groq.com/docs/
- Model Info: https://console.groq.com/docs/models
- Python SDK: Groq uses the OpenAI Python SDK
- Support: https://support.groq.com

---

**Last Updated**: 2026-09-01
