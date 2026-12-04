# DEV only: build the app and serve it from a Node container (plan 3.1).
FROM node:22-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build && chown -R node:node /app
USER node
EXPOSE 5173
# Serves dist/ and forwards /api to the backend (vite.config.ts).
CMD ["npx", "vite", "preview", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]
