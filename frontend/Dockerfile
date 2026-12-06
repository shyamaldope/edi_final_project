# Frontend dev image (Vite dev server). The source is bind-mounted by docker-compose.
FROM node:22-alpine
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]
