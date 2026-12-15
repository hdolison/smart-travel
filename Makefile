.PHONY: verify backend-test backend-jar frontend-build expert-test dev-up compose-config compose-up

verify: backend-test frontend-build expert-test compose-config

backend-test:
	cd backend && mvn test

backend-jar:
	cd backend && mvn -DskipTests package
	mkdir -p deploy/app
	cp backend/target/smart-travel-agent-*.jar deploy/app/backend.jar

frontend-build:
	cd frontend && npm run typecheck && npm run build

expert-test:
	cd expert-team && python -m pytest

compose-config:
	cd deploy && docker compose config >/dev/null

dev-up:
	cd deploy && sh prepare-dirs.sh
	cd deploy && docker compose -f compose.yaml -f compose.dev.yaml up -d mysql redis china-travel-kit

compose-up: backend-jar
	cd deploy && sh prepare-dirs.sh
	cd deploy && docker compose up -d --build
