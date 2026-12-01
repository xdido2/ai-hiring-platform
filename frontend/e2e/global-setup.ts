import { execFileSync } from "node:child_process";
import { API } from "./helpers";

/**
 * Spend guard: e2e runs dozens of interviews. They must never reach the real
 * Zehnmind gateway by accident (a stack started without
 * docker-compose.fake.yml uses the key from the shell). Refuses to run unless
 * every AI provider of the API and worker containers is `fake`, or
 * E2E_ALLOW_LIVE=1 is set on purpose.
 */
function assertFakeProviders() {
  if (process.env.E2E_ALLOW_LIVE === "1") return;
  for (const name of [process.env.E2E_API_CONTAINER ?? "hiring-api-1", process.env.E2E_WORKER_CONTAINER ?? "hiring-worker-1"]) {
    let env: string;
    try {
      env = execFileSync("docker", ["inspect", name, "--format", "{{range .Config.Env}}{{println .}}{{end}}"]).toString();
    } catch {
      throw new Error(`e2e spend guard: cannot inspect ${name}; start the stack with docker-compose.fake.yml or set E2E_ALLOW_LIVE=1`);
    }
    const live = env
      .split("\n")
      .filter((line) => /^(LLM|STT|TTS|EMBEDDINGS|RERANKER)_PROVIDER=/.test(line) && !line.endsWith("=fake"));
    if (live.length) {
      throw new Error(`e2e spend guard: ${name} uses real providers (${live.join(", ")}). Recreate it with -f docker-compose.fake.yml, or set E2E_ALLOW_LIVE=1.`);
    }
  }
}

/**
 * The backend rate-limits invites and public applies per IP and hour
 * (SEC-24); repeated local runs all come from one IP and would trip it.
 * Against the local, disposable fake-provider stack only, the counters are
 * reset before a run. Set E2E_RESET_LIMITS=0 to keep them.
 */
export default function globalSetup() {
  if (!/localhost|127\.0\.0\.1/.test(API)) return;
  assertFakeProviders();
  if (process.env.E2E_RESET_LIMITS === "0") return;
  const container = process.env.E2E_REDIS_CONTAINER ?? "hiring-redis-1";
  try {
    execFileSync("docker", ["exec", container, "sh", "-c", "redis-cli --scan --pattern 'rl:*' | xargs -r redis-cli del"], { stdio: "ignore" });
  } catch {
    console.warn(`could not reset rate limits in ${container}; tests may hit 429 on repeated runs`);
  }
}
