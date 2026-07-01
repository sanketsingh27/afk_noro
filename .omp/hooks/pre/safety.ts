import type { HookAPI } from "@oh-my-pi/pi-coding-agent/extensibility/hooks";

const ENV_ACCESS_REASON = "Access to .env files is blocked. Use .env.sample instead.";
const DANGEROUS_RM_REASON = "Dangerous recursive rm command blocked by OMP safety policy.";


function hasBlockedEnvReference(value: string): boolean {
  const envReferences = value.match(/[^\s"'`=,:;|&<>()[\]{}]*\.env[^\s"'`=,:;|&<>()[\]{}]*/g) ?? [];

  for (const reference of envReferences) {
    if (reference !== ".env.sample" && !reference.endsWith("/.env.sample")) {
      return true;
    }
  }

  return false;
}

function isDangerousRm(command: string): boolean {
  const normalized = command.toLowerCase().replace(/\s+/g, " ").trim();

  const dangerousPatterns = [
    /\brm\s+.*-[a-z]*r[a-z]*f/,
    /\brm\s+.*-[a-z]*f[a-z]*r/,
    /\brm\s+.*--recursive\s+.*--force/,
    /\brm\s+.*--force\s+.*--recursive/,
    /\brm\s+.*--recursive\s+.*-[a-z]*f[a-z]*/,
    /\brm\s+.*-[a-z]*f[a-z]*\s+.*--recursive/,
    /\brm\s+.*--force\s+.*-[a-z]*r[a-z]*/,
    /\brm\s+.*-[a-z]*r[a-z]*\s+.*--force/,
    /\brm\s+.*-[a-z]*r[a-z]*\s+.*-[a-z]*f[a-z]*/,
    /\brm\s+.*-[a-z]*f[a-z]*\s+.*-[a-z]*r[a-z]*/,
  ];

  for (const pattern of dangerousPatterns) {
    if (pattern.test(normalized)) {
      return true;
    }
  }

  return false;
}

function getInputString(input: unknown, key: "command" | "path" | "file_path"): string {
  if (!input || typeof input !== "object" || !(key in input)) {
    return "";
  }

  const value = (input as Record<string, unknown>)[key];
  return typeof value === "string" ? value : String(value ?? "");
}

export default function (pi: HookAPI): void {
  pi.on("tool_call", async (event) => {
    const toolName = event.toolName.toLowerCase();
    const input = event.input ?? {};

    if (toolName === "bash") {
      const command = getInputString(input, "command");

      if (hasBlockedEnvReference(command)) {
        return { block: true, reason: ENV_ACCESS_REASON };
      }

      if (isDangerousRm(command)) {
        return { block: true, reason: DANGEROUS_RM_REASON };
      }
    }

    if (["read", "edit", "write"].includes(toolName)) {
      const path = getInputString(input, "path") || getInputString(input, "file_path");

      if (hasBlockedEnvReference(path)) {
        return { block: true, reason: ENV_ACCESS_REASON };
      }
    }
  });
}
