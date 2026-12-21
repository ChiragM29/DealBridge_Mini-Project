# DealBridge on Hugging Face Spaces (a Docker Space; Hugging Face now asks for PRO to create one) or on any server that runs a
# Docker image, such as Azure Container Apps (1 vCPU and 2 GB of memory are enough: the site peaks near 1 GB while reading quotations).
# Hugging Face builds this from the files that deploy_hf.py uploads. The same image can be tried on a laptop with Docker:
#   python deploy_hf.py --folder space_build        writes the Space's files into space_build
#   docker build -t dealbridge space_build
#   docker run --rm -p 7860:7860 -e GROQ_API_KEY dealbridge        then open http://localhost:7860
FROM python:3.12-slim

# libgomp: XGBoost and the OCR runtime; libglib: OpenCV, which the OCR uses to read images
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Spaces run the app as user 1000, so the app's files belong to that user
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUNBUFFERED=1 PYTHONUTF8=1 PIP_NO_CACHE_DIR=1
WORKDIR /home/user/app

COPY --chown=user requirements.txt constraints.txt ./
# On a slow connection a large download can break off; pip then starts again (up to five tries) and reuses the files it already has.
# The download cache is deleted afterwards, so the image stays small.
RUN ok=0; for try in 1 2 3 4 5; do \
        env -u PIP_NO_CACHE_DIR pip install --user --timeout 120 --retries 10 -r requirements.txt -c constraints.txt && ok=1 && break; \
        echo "pip stopped (try $try of 5); trying again"; sleep 10; \
    done; rm -rf /home/user/.cache/pip; [ "$ok" = 1 ]

COPY --chown=user . .
# on the internet: listen on the Space's port, mark the login cookie for HTTPS, keep the companies' paperwork on. A server has no
# local model (Ollama) to fall back on, so LLM_FALLBACK is empty: when Groq's daily limit is spent, the AIs go on at once in plain
# sentences instead of waiting minutes for a model that is not there.
ENV HOST=0.0.0.0 PORT=7860 DEALBRIDGE_PUBLIC=1 DEALBRIDGE_WORKFLOW=1 LLM_FALLBACK=""
# make the demo database, the handbooks' search index (and fetch its sentence model) and try the models now, so the first visitor
# does not wait and a broken package shows in the build log instead of on the website
RUN python prepare_space.py

EXPOSE 7860
CMD ["python", "serve_web.py"]
