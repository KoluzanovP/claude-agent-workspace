FROM node:20-slim

WORKDIR /app

# Install deps first for layer caching
COPY package.json ./
RUN npm install

# Copy the rest of the app
COPY . .

EXPOSE 5173

# Dev server with hot reload. For production, run `npm run build` and serve
# ./dist with any static file server.
CMD ["npm", "run", "dev"]
