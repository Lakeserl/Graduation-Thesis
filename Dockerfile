# ---------- BASE ----------
FROM node:22-alpine AS base

# Enable pnpm via corepack
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable

WORKDIR /

# ---------- DEPENDENCIES ----------
FROM base AS deps

# Copy lockfiles
COPY package.json pnpm-lock.yaml ./

# Install dependencies
RUN pnpm install --frozen-lockfile

# ---------- BUILD ----------
FROM base AS builder

COPY --from=deps /node_modules /node_modules
COPY . .

# Build Next.js
RUN pnpm build

# ---------- PRODUCTION ----------
FROM node:22-alpine AS runner

WORKDIR /

ENV NODE_ENV=production

# Enable pnpm via corepack
ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable

# Copy required files only
COPY --from=builder /.next ./.next
COPY --from=builder /public /public
COPY --from=builder /node_modules /node_modules
COPY --from=builder /package.json /package.json
COPY --from=builder /next.config.* ./

EXPOSE 3000

CMD ["pnpm", "start"]
