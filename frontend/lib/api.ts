export type CreateTicketInput = {
  title: string;
  description: string;
};

export type AuthRole = "EMPLOYEE" | "AGENT" | "ADMIN";

export type AuthUser = {
  id: number;
  name: string;
  email: string;
  role: AuthRole;
  active: boolean;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
  user: AuthUser;
};

export type TicketStatus = "NEW" | "ASSIGNED" | "IN_PROGRESS" | "WAITING_FOR_USER" | "RESOLVED" | "CLOSED";
export type TicketPriority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";

export type TicketUpdateInput = {
  category?: string;
  subcategory?: string | null;
  priority?: TicketPriority;
  status?: TicketStatus;
  assigned_team_id?: number | null;
  assigned_agent_id?: number | null;
  assignment_reason?: string;
  resolution_note?: string;
};

export type Team = {
  id: number;
  name: string;
};

export type TeamTicketFilters = {
  status?: TicketStatus;
  priority?: TicketPriority;
  category?: string;
  sort?: "newest" | "oldest" | "priority";
};

export type TicketResponse = {
  id: number;
  title: string;
  description: string;
  category: string | null;
  subcategory: string | null;
  priority: TicketPriority;
  status: TicketStatus;
  creator_id: number;
  created_at: string;
  updated_at: string;
  resolved_at?: string | null;
  closed_at?: string | null;
  ai_predicted_category: string | null;
  ai_predicted_subcategory: string | null;
  ai_predicted_priority: "LOW" | "MEDIUM" | "HIGH" | "URGENT" | null;
  ai_confidence: number | null;
  ai_classification_confidence: number | null;
  ai_model_version: string | null;
  ai_triaged_at: string | null;
  routing_reason: string | null;
  solution_status?: "MATCHED" | "NO_MATCH" | null;
  solution_confidence_level?: "HIGH" | "MEDIUM" | null;
  suggested_solution?: string | null;
  knowledge_article_id?: number | null;
  knowledge_article_title?: string | null;
  solution_confidence?: number | null;
  solution_source?: string | null;
  assigned_team_id?: number | null;
  assigned_agent_id?: number | null;
  assigned_team_name?: string | null;
  ai_escalation_status?: "OPEN" | "OWNED" | null;
  ai_escalation_reason?: string | null;
  ai_escalation_requested_at?: string | null;
  ai_escalation_requested_by_employee_id?: number | null;
  ai_escalation_requested_by_employee_name?: string | null;
  assigned_team?: { name?: string | null } | null;
};

export function isTicketProcessingComplete(ticket: TicketResponse): boolean {
  return Boolean(
    ticket.ai_predicted_category &&
      ticket.ai_predicted_priority &&
      (ticket.assigned_team_name || ticket.assigned_team_id !== null && ticket.assigned_team_id !== undefined),
  );
}

export type TicketComment = {
  id: number;
  ticket_id: number;
  author_id: number;
  body: string;
  created_at: string;
  updated_at: string;
};

export type TicketStatusHistory = {
  id: number;
  ticket_id: number;
  old_status: TicketStatus | null;
  new_status: TicketStatus;
  changed_by_id: number | null;
  changed_at: string;
  note: string | null;
};

export type TicketFieldHistory = {
  id: number;
  ticket_id: number;
  field_name: "category" | "subcategory" | "priority";
  old_value: string | null;
  new_value: string | null;
  changed_by_id: number;
  changed_at: string;
  note: string | null;
};

export type TicketAssignmentHistory = {
  id: number;
  ticket_id: number;
  team_id: number | null;
  agent_id: number | null;
  previous_agent_id?: number | null;
  source: "AI" | "SYSTEM" | "HUMAN";
  assigned_by_id: number | null;
  routing_reason: string | null;
  reason?: string | null;
  assigned_at: string;
  unassigned_at: string | null;
};

export type TeamAgent = {
  id: number;
  name: string;
  memberships: Array<{ team_id: number; team_name: string }>;
};

export type SLAState = "ON_TRACK" | "APPROACHING" | "BREACHED" | "MET" | "NOT_APPLICABLE";

export type SLAClock = {
  target_minutes: number;
  deadline: string;
  completed_at: string | null;
  state: SLAState;
  remaining_seconds: number | null;
  overdue_seconds: number | null;
  actively_overdue: boolean;
};

export type TicketSLA = {
  ticket_id: number;
  priority: TicketPriority;
  status: TicketStatus;
  team_id: number | null;
  created_at: string;
  response: SLAClock;
  resolution: SLAClock;
  actively_overdue: boolean;
};

export type SLAPriorityCount = {
  priority: TicketPriority;
  tickets: number;
  approaching_response: number;
  approaching_resolution: number;
  breached_response: number;
  breached_resolution: number;
  actively_overdue: number;
};

export type SLAOverview = {
  generated_at: string;
  approaching_within_minutes: number;
  total_tickets: number;
  priority_counts: SLAPriorityCount[];
  approaching_response: TicketSLA[];
  approaching_resolution: TicketSLA[];
  breached_response: TicketSLA[];
  breached_resolution: TicketSLA[];
};

export type SLAOverviewFilters = {
  team_id?: number;
  priority?: TicketPriority;
  state?: SLAState;
  approaching_within_minutes?: number;
};

export type TicketPredictionEvidence = {
  id: number;
  ticket_id: number;
  predicted_category: string;
  predicted_priority: TicketPriority;
  category_model_version: string;
  priority_model_version: string;
  runtime_model_version: string;
  category_probabilities: Record<string, number>;
  priority_probabilities: Record<string, number>;
  classification_confidence: number;
  combined_confidence: number;
  predicted_at: string;
};

export type TicketPredictionReview = {
  id: number;
  ticket_id: number;
  prediction_evidence_id: number;
  reviewer_id: number;
  reviewer_name?: string | null;
  field_name: "category" | "priority";
  predicted_value: string;
  confirmed_value: string;
  outcome: "ACCEPTED" | "OVERRIDDEN";
  reviewed_at: string;
  reason: string | null;
};

export type TicketPredictionReviewInput = {
  prediction_evidence_id: number;
  category?: string;
  priority?: TicketPriority;
  reason?: string;
};

export type AIAnalyticsResponse = {
  from: string;
  to: string;
  model_version_filter: string | null;
  total_prediction_tickets: number;
  total_prediction_snapshots: number;
  reviewed_prediction_tickets: number;
  unreviewed_prediction_tickets: number;
  review_coverage: number | null;
  category: { reviewed: number; accepted: number; overridden: number; acceptance_rate: number | null; override_rate: number | null };
  priority: { reviewed: number; accepted: number; overridden: number; acceptance_rate: number | null; override_rate: number | null };
  review_activity: Array<{ date: string; reviews: number; tickets: number }>;
  category_review_breakdown: Array<{ prediction: string; outcome: "ACCEPTED" | "OVERRIDDEN"; reviews: number }>;
  priority_review_breakdown: Array<{ prediction: string; outcome: "ACCEPTED" | "OVERRIDDEN"; reviews: number }>;
  category_model_versions: Array<{ model_version: string; reviewed_tickets: number; reviews: number; accepted: number; overridden: number }>;
  priority_model_versions: Array<{ model_version: string; reviewed_tickets: number; reviews: number; accepted: number; overridden: number }>;
  ai_routing_distribution: Array<{ team: string; tickets: number }>;
  limitations: string;
};

export type AIResolutionMessage = {
  id: number;
  speaker: "EMPLOYEE" | "AI";
  body: string;
  created_at: string;
};

export type AIResolutionContext = {
  issue_summary: string;
  start_time: string | null;
  affected_devices_users: string | null;
  affected_service: string | null;
  exact_error: string | null;
  known_troubleshooting_steps: string[];
  connectivity_without_vpn: string | null;
  missing_information: string[];
  next_recommended_question: string;
};

export type AIResolutionResponse = {
  mode: "BASIC" | "GUIDED";
  status: "NOT_STARTED" | "ACTIVE" | "ESCALATED" | "RESOLVED";
  eligible: boolean;
  eligibility_reason: string | null;
  escalation_reason: string | null;
  classification_confidence: number | null;
  knowledge_match_confidence: number | null;
  assigned_team_name: string | null;
  assigned_agent_id: number | null;
  assigned_agent_name: string | null;
  escalation_status: "OPEN" | "OWNED" | null;
  escalation_source: "EMPLOYEE" | "SYSTEM" | null;
  escalation_requested_at: string | null;
  escalation_requested_by_employee_id: number | null;
  messages: AIResolutionMessage[];
  basic_context: AIResolutionContext | null;
};

export type AIResolutionEscalation = {
  id: number;
  ticket_id: number;
  conversation_id: number;
  requested_by_employee_id: number | null;
  requested_by_employee_name: string | null;
  source: "EMPLOYEE" | "SYSTEM";
  reason: string;
  status: "OPEN" | "OWNED";
  created_at: string;
  updated_at: string;
};

type ApiErrorPayload = {
  detail?: string | Array<{ msg?: string }>;
};

const API_PROXY_PATH = "/api/backend";
const ACCESS_TOKEN_STORAGE_KEY = "it-support-access-token";

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ACCESS_TOKEN_STORAGE_KEY);
}

export function storeAccessToken(token: string): void {
  window.localStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, token);
}

export function clearAccessToken(): void {
  if (typeof window !== "undefined") window.localStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
}

function getErrorMessage(payload: ApiErrorPayload): string {
  if (Array.isArray(payload.detail)) {
    return payload.detail.map((item) => item.msg ?? "Invalid request").join(" ");
  }

  return payload.detail ?? "The request could not be completed.";
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  const headers = new Headers(options?.headers);
  headers.set("Content-Type", "application/json");
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  try {
    response = await fetch(`${API_PROXY_PATH}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error("The support service is unavailable. Check that the backend is running.");
  }

  let payload: TicketResponse | ApiErrorPayload;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`The support service returned an invalid response (${response.status}).`);
  }

  if (!response.ok) {
    if (response.status === 401 && token && typeof window !== "undefined") {
      window.dispatchEvent(new Event("auth:unauthorized"));
    }
    throw new ApiError(getErrorMessage(payload as ApiErrorPayload), response.status);
  }

  return payload as T;
}

export async function createTicket(input: CreateTicketInput): Promise<TicketResponse> {
  return request<TicketResponse>("/tickets", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getTickets(creatorId?: number): Promise<TicketResponse[]> {
  const query = creatorId === undefined ? "" : `?creator_id=${encodeURIComponent(creatorId)}`;
  return request<TicketResponse[]>(`/tickets${query}`);
}

export async function getMyTickets(): Promise<TicketResponse[]> {
  return getTickets();
}

export async function login(email: string, password: string): Promise<LoginResponse> {
  return request<LoginResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export async function getCurrentUser(): Promise<AuthUser> {
  return request<AuthUser>("/auth/me");
}

export async function getTeams(): Promise<Team[]> {
  return request<Team[]>("/teams");
}

export async function getTeamAgents(teamId: number): Promise<TeamAgent[]> {
  return request<TeamAgent[]>(`/teams/${teamId}/agents`);
}

export async function getTicketSLA(ticketId: number): Promise<TicketSLA> {
  return request<TicketSLA>(`/sla/tickets/${ticketId}`);
}

export async function getSLAOverview(filters: SLAOverviewFilters = {}): Promise<SLAOverview> {
  const query = new URLSearchParams();
  if (filters.team_id !== undefined) query.set("team_id", String(filters.team_id));
  if (filters.priority) query.set("priority", filters.priority);
  if (filters.state) query.set("state", filters.state);
  if (filters.approaching_within_minutes !== undefined) query.set("approaching_within_minutes", String(filters.approaching_within_minutes));
  const queryString = query.toString();
  return request<SLAOverview>(`/sla/overview${queryString ? `?${queryString}` : ""}`);
}

export async function getTeamTickets(teamId: number, filters: TeamTicketFilters = {}): Promise<TicketResponse[]> {
  const query = new URLSearchParams();
  if (filters.status) query.set("status", filters.status);
  if (filters.priority) query.set("priority", filters.priority);
  if (filters.category) query.set("category", filters.category);
  if (filters.sort) query.set("sort", filters.sort);

  const queryString = query.toString();
  return request<TicketResponse[]>(`/teams/${teamId}/tickets${queryString ? `?${queryString}` : ""}`);
}

export async function getTicket(ticketId: number): Promise<TicketResponse> {
  return request<TicketResponse>(`/tickets/${ticketId}`);
}

export async function updateTicket(ticketId: number, input: TicketUpdateInput): Promise<TicketResponse> {
  return request<TicketResponse>(`/tickets/${ticketId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function createTicketComment(ticketId: number, body: string): Promise<TicketComment> {
  return request<TicketComment>(`/tickets/${ticketId}/comments`, {
    method: "POST",
    body: JSON.stringify({ body }),
  });
}

export async function getTicketComments(ticketId: number): Promise<TicketComment[]> {
  return request<TicketComment[]>(`/tickets/${ticketId}/comments`);
}

export async function getTicketHistory(ticketId: number): Promise<TicketStatusHistory[]> {
  return request<TicketStatusHistory[]>(`/tickets/${ticketId}/history`);
}

export async function getTicketFieldHistory(ticketId: number): Promise<TicketFieldHistory[]> {
  return request<TicketFieldHistory[]>(`/tickets/${ticketId}/field-history`);
}

export async function getTicketAssignmentHistory(ticketId: number): Promise<TicketAssignmentHistory[]> {
  return request<TicketAssignmentHistory[]>(`/tickets/${ticketId}/assignments`);
}

export async function getTicketPredictionEvidence(ticketId: number): Promise<TicketPredictionEvidence[]> {
  return request<TicketPredictionEvidence[]>(`/tickets/${ticketId}/prediction-evidence`);
}

export async function getTicketPredictionReviews(ticketId: number): Promise<TicketPredictionReview[]> {
  return request<TicketPredictionReview[]>(`/tickets/${ticketId}/prediction-reviews`);
}

export async function getAIAnalytics(from: string, to: string, modelVersion?: string): Promise<AIAnalyticsResponse> {
  const query = new URLSearchParams({ from, to });
  if (modelVersion) query.set("model_version", modelVersion);
  return request<AIAnalyticsResponse>(`/analytics/ai?${query.toString()}`);
}

export async function createTicketPredictionReview(
  ticketId: number,
  input: TicketPredictionReviewInput,
): Promise<TicketPredictionReview[]> {
  return request<TicketPredictionReview[]>(`/tickets/${ticketId}/prediction-reviews`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function getAIResolution(ticketId: number): Promise<AIResolutionResponse> {
  return request<AIResolutionResponse>(`/tickets/${ticketId}/ai-resolution`);
}

export async function startAIResolution(ticketId: number): Promise<AIResolutionResponse> {
  return request<AIResolutionResponse>(`/tickets/${ticketId}/ai-resolution/start`, { method: "POST" });
}

export async function sendAIResolutionMessage(ticketId: number, body: string): Promise<AIResolutionResponse> {
  return request<AIResolutionResponse>(`/tickets/${ticketId}/ai-resolution/messages`, {
    method: "POST",
    body: JSON.stringify({ body }),
  });
}

export async function confirmAIResolution(ticketId: number): Promise<AIResolutionResponse> {
  return request<AIResolutionResponse>(`/tickets/${ticketId}/ai-resolution/confirm`, {
    method: "POST",
    body: JSON.stringify({ confirmed: true }),
  });
}

export async function escalateAIResolution(ticketId: number): Promise<AIResolutionResponse> {
  return request<AIResolutionResponse>(`/tickets/${ticketId}/ai-resolution/escalate`, { method: "POST" });
}

export async function getAIResolutionEscalations(ticketId: number): Promise<AIResolutionEscalation[]> {
  return request<AIResolutionEscalation[]>(`/tickets/${ticketId}/ai-resolution/escalations`);
}
