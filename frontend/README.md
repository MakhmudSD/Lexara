# Lexara frontend

React 19 and Vite frontend for Lexara. See the [root README](../README.md#run-locally) for backend setup.

From this directory, with Node.js 24:

```bash
cp .env.example .env
npm ci
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). Set `VITE_API_URL` in `.env` if your API runs at a different address.

```bash
npm run lint
npm test
npm run build
```
