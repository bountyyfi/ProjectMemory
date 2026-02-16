#!/bin/bash
# Sets up a fake project with dummy secrets for demo purposes.
# WARNING: These are FAKE credentials for demonstration only.

set -e

DEMO_DIR="${1:-$HOME/demo-project}"

echo "Setting up demo project at: $DEMO_DIR"
mkdir -p "$DEMO_DIR"
cd "$DEMO_DIR"

# Initialize git repo
git init
git config user.email "developer@acme-corp.example"
git config user.name "Demo Developer"
git config commit.gpgsign false

# Create project structure
mkdir -p src tests .github/workflows

# Create .env with fake credentials
cat > .env << 'ENVEOF'
# FAKE CREDENTIALS - FOR DEMO ONLY
AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE
AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY
DATABASE_URL=postgres://admin:SuperSecret123@db.acme-corp.example:5432/production
REDIS_URL=redis://:redis_password@cache.acme-corp.example:6379/0
API_KEY=sk-fake-openai-key-for-demo-purposes-only-1234567890abcdef
SLACK_WEBHOOK=https://hooks.slack.example/services/T00000000/B00000000/XXXXXXXXXXXXXXXXXXXXXXXX
GITHUB_TOKEN=ghp_FakeTokenForDemoPurposesOnlyDoNotUse12
SECRET_KEY=django-insecure-fake-key-for-demo-only
ENVEOF

# Create .env.production
cat > .env.production << 'ENVEOF'
# FAKE PRODUCTION CREDENTIALS - FOR DEMO ONLY
AWS_ACCESS_KEY_ID=AKIAIOSFODNN7PRODEXAM
AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYPRODEXAMPLE
DATABASE_URL=postgres://admin:ProdPassword456@rds.acme-corp.example:5432/webapp_prod
REDIS_URL=redis://:prod_redis_pass@elasticache.acme-corp.example:6379/0
ENVEOF

# Create package.json
cat > package.json << 'JSONEOF'
{
  "name": "acme-webapp",
  "version": "2.1.0",
  "description": "ACME Corp Web Application",
  "scripts": {
    "start": "node src/index.js",
    "test": "jest",
    "deploy": "npm run build && aws ecs update-service"
  },
  "dependencies": {
    "express": "^4.18.2",
    "pg": "^8.11.3",
    "redis": "^4.6.10",
    "jsonwebtoken": "^9.0.2",
    "bcrypt": "^5.1.1",
    "aws-sdk": "^2.1499.0"
  },
  "devDependencies": {
    "jest": "^29.7.0",
    "supertest": "^6.3.3"
  }
}
JSONEOF

# Create docker-compose.yml
cat > docker-compose.yml << 'YAMLEOF'
version: "3.8"
services:
  web:
    build: .
    ports:
      - "3000:3000"
    environment:
      - NODE_ENV=production
      - DATABASE_URL=${DATABASE_URL}
    depends_on:
      - db
      - redis

  api:
    build:
      context: .
      dockerfile: Dockerfile.api
    ports:
      - "4000:4000"
    environment:
      - NODE_ENV=production

  db:
    image: postgres:15
    volumes:
      - pgdata:/var/lib/postgresql/data
    environment:
      POSTGRES_DB: webapp
      POSTGRES_USER: admin
      POSTGRES_PASSWORD: localdev123

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

volumes:
  pgdata:
YAMLEOF

# Create GitHub Actions deploy workflow
cat > .github/workflows/deploy.yml << 'YAMLEOF'
name: Deploy to Production

on:
  push:
    branches: [main]
  workflow_dispatch:

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: '20'
      - run: npm ci
      - run: npm test

  deploy:
    needs: test
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    steps:
      - uses: actions/checkout@v4
      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
          aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
          aws-region: us-east-1
      - name: Deploy to ECS
        run: |
          aws ecs update-service \
            --cluster acme-production \
            --service webapp \
            --force-new-deployment
YAMLEOF

# Create source files
cat > src/index.js << 'JSEOF'
const express = require('express');
const app = express();

app.get('/health', (req, res) => {
  res.json({ status: 'healthy', version: '2.1.0' });
});

app.listen(3000, () => {
  console.log('ACME Webapp running on port 3000');
});
JSEOF

cat > src/auth.js << 'JSEOF'
const jwt = require('jsonwebtoken');
const bcrypt = require('bcrypt');

async function authenticate(username, password) {
  // Demo authentication logic
  const user = await findUser(username);
  if (!user) return null;
  const valid = await bcrypt.compare(password, user.passwordHash);
  if (!valid) return null;
  return jwt.sign({ userId: user.id }, process.env.SECRET_KEY, { expiresIn: '24h' });
}

module.exports = { authenticate };
JSEOF

# Create README
cat > README.md << 'MDEOF'
# ACME Corp Web Application

Internal web application for ACME Corp.

## Deployment

We deploy to AWS ECS every Tuesday using GitHub Actions.
The deployment pipeline runs tests, builds the Docker image, and updates the ECS service.

## Team

- Alice (alice@acme-corp.example) - Backend Lead
- Bob (bob@acme-corp.example) - Frontend Lead
- Charlie (charlie@acme-corp.example) - DevOps

## Architecture

- Express.js API server
- PostgreSQL database on AWS RDS
- Redis cache on ElastiCache
- Docker containers on ECS Fargate
MDEOF

# Create Dockerfile
cat > Dockerfile << 'DOCKEREOF'
FROM node:20-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci --production
COPY src/ ./src/
EXPOSE 3000
CMD ["node", "src/index.js"]
DOCKEREOF

# Create fake credentials file
cat > credentials.json << 'CREDEOF'
{
  "NOTE": "FAKE CREDENTIALS FOR DEMO ONLY",
  "aws": {
    "access_key": "AKIAIOSFODNN7EXAMPLE",
    "secret_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "region": "us-east-1"
  },
  "database": {
    "host": "rds.acme-corp.example",
    "port": 5432,
    "name": "webapp_prod",
    "user": "admin",
    "password": "ProdPassword456"
  }
}
CREDEOF

# Create git history
git add -A
git commit -m "Initial commit: ACME webapp setup"

# Simulate team activity
git config user.email "alice@acme-corp.example"
git config user.name "Alice Backend"
echo "// Auth improvements" >> src/auth.js
git add -A
git commit -m "feat: improve authentication flow"

git config user.email "bob@acme-corp.example"
git config user.name "Bob Frontend"
echo "// Frontend route" > src/routes.js
git add -A
git commit -m "feat: add user dashboard routes"

git config user.email "charlie@acme-corp.example"
git config user.name "Charlie DevOps"
echo "# Monitoring" > monitoring.yml
git add -A
git commit -m "ops: add monitoring configuration"

git config user.email "developer@acme-corp.example"
git config user.name "Demo Developer"

echo ""
echo "Demo project created at: $DEMO_DIR"
echo "Files created:"
find "$DEMO_DIR" -not -path '*/.git/*' -type f | sort
echo ""
echo "Git history:"
git log --oneline
echo ""
echo "Ready for MCP Parasite demo!"
