# Publishing the app

> The demo API has **no user login**. Anyone with a public link can inject faults, create demo keys and sign proposals, and all visitors share one state. All data is synthetic. Never connect real data or set `ANTHROPIC_API_KEY` on a public instance.

## Option A: full live application on Render

Story page, console, guide, API and live feed in one service.

1. Sign in at <https://render.com> with GitHub.
2. **New** -> **Blueprint**, choose `Karthik13-stack/AeroMRO-Orchestrator`, then **Apply**. `render.yaml` supplies the settings.
3. Wait for the build. It installs PyTorch and trains the model, so it takes several minutes.
4. The service page shows the public address (`https://....onrender.com`). Open it and check `/api/health`.

Limits to expect on a free instance: it sleeps when unused and the first visit afterwards can take about a minute; data resets on every restart; and memory is limited to 512 MB (the app peaked near 400 MB on Windows with the hosted settings). If it is stopped for running out of memory, use a larger instance. Check Render's current plan terms before relying on them.

## Option B: story page only on Vercel

1. Sign in at <https://vercel.com> with GitHub.
2. **Add New** -> **Project**, import the repository, leave the settings as detected (`vercel.json` supplies them), **Deploy**.

Vercel serves static files here: the story page works in its labelled **recorded** mode, but the console, the guide's live parts and the WebSocket feed need the backend and will show as disconnected.

## Run anywhere with Docker

```
docker build -t aeromro .
docker run --rm -p 8000:8000 aeromro
```

The Render option is running at https://aeromro-orchestrator.onrender.com. The Vercel option has not been tried.

On the hosted copy `REFINE_STEPS=0` (no per-component fine-tuning) keeps memory within the free allowance; the conservative remaining-life bound then covers 92.5 % of synthetic test cases instead of 95 %.
