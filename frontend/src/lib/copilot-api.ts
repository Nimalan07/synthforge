const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export interface CopilotChatRequest {
  question: string;
  organization_id?: string;
  synthesis_run_id?: string;
  dp_run_id?: string;
  dataset_id?: string;
  intent?: "fidelity" | "privacy" | "utility" | "recommendation";
}

export interface CopilotChatResponse {
  answer: string;
  agent: string;
  context_used: boolean;
  sources: {
    synthesis_run_id?: string | null;
    dp_run_id?: string | null;
    dataset_id?: string | null;
    dataset_name?: string | null;
    dataset_version?: number | null;
    algorithm?: string | null;
    fidelity_run_id?: string | null;
    utility_run_id?: string | null;
    privacy_run_id?: string | null;
  };
  warnings: string[];
}

export interface CopilotHealth {
  status: string;
  ollama: string;
  model: string;
  model_available: boolean;
  graph_ready: boolean;
  demo_mode?: boolean;
}

export interface CopilotCapability {
  agent: string;
  name: string;
  description: string;
  example_question: string;
}

async function copilotFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      "X-Requested-With": "XMLHttpRequest",
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("synthforge:unauthorized"));
    }
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const copilotApi = {
  getHealth: () => copilotFetch<CopilotHealth>("/copilot/health"),
  getCapabilities: () => copilotFetch<CopilotCapability[]>("/copilot/capabilities"),
  chat: (payload: CopilotChatRequest) =>
    copilotFetch<CopilotChatResponse>("/copilot/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
