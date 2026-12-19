export type ConfidenceLevel = "high" | "medium" | "low";

export interface Ingredient {
  name: string;
  quantity: string | null;
  confidence: ConfidenceLevel;
}

export interface RecipeStep {
  step: number;
  instruction: string;
  timestamp: string | null;
  visual_cue: string | null;
  confidence: ConfidenceLevel;
}

export interface RecipeData {
  title: string;
  ingredients: Ingredient[];
  steps: RecipeStep[];
  uncertain_details: string[];
}

export interface TranscriptSegment {
  start_time: string;
  text: string;
}

export interface RecipeDetailResponse {
  recipeId: string;
  version: string;
  status: string;
  approved: boolean;
  confidence: ConfidenceLevel;
  recipe: RecipeData;
  transcriptSegments: TranscriptSegment[];
  isMock?: boolean;
}

export interface JobSummary {
  recipeId: string;
  jobId: string;
  title: string;
  status: "UPLOADED" | "PROCESSING" | "COMPLETED" | "FAILED" | string;
  updatedAt: string;
  error?: string | null;
}

export const MOCK_JOBS: JobSummary[] = [
  {
    recipeId: "R001",
    jobId: "J001",
    title: "Gajar Halwa (Homestyle)",
    status: "COMPLETED",
    updatedAt: "2026-12-19T14:25:00Z",
  },
  {
    recipeId: "R002",
    jobId: "J001",
    title: "Sunday Aloo Paratha",
    status: "PROCESSING",
    updatedAt: "2026-12-19T14:28:00Z",
  },
  {
    recipeId: "R003",
    jobId: "J001",
    title: "Masala Chai",
    status: "UPLOADED",
    updatedAt: "2026-12-19T14:29:00Z",
  },
  {
    recipeId: "R004",
    jobId: "J001",
    title: "Corrupted Clip Test",
    status: "FAILED",
    updatedAt: "2026-12-19T14:10:00Z",
    error: "No audio stream found in uploaded MP4.",
  },
];

export const MOCK_RECIPES: Record<string, RecipeDetailResponse> = {
  R001: {
    recipeId: "R001",
    version: "V01",
    status: "COMPLETED",
    approved: false,
    confidence: "low",
    isMock: true,
    recipe: {
      title: "Gajar Halwa (Homestyle)",
      ingredients: [
        { name: "ghee", quantity: "thoda sa", confidence: "low" },
        { name: "carrots", quantity: null, confidence: "medium" },
        { name: "milk", quantity: null, confidence: "medium" },
        { name: "sugar", quantity: "andaaz se", confidence: "low" },
        { name: "elaichi powder", quantity: "thoda sa", confidence: "low" },
      ],
      steps: [
        {
          step: 1,
          instruction: "Kadhai mein thoda sa ghee garam karein.",
          timestamp: "00:00",
          visual_cue: "heating ghee; ghee melting in kadhai",
          confidence: "low",
        },
        {
          step: 2,
          instruction: "Ab kaddukas ki hui carrots daal kar achhe se bhunein.",
          timestamp: "00:05",
          visual_cue: "stirring carrots; grated carrots sizzling in pan",
          confidence: "medium",
        },
        {
          step: 3,
          instruction: "Jab color badal jaye toh isme milk daal dein.",
          timestamp: "00:10",
          visual_cue: "pouring milk into carrots; carrots softening and turning bright orange",
          confidence: "low",
        },
        {
          step: 4,
          instruction: "Andaaz se sugar aur thoda sa elaichi powder milayein.",
          timestamp: "00:15",
          visual_cue: "simmering and stirring mixture; milk reducing and thickening",
          confidence: "low",
        },
      ],
      uncertain_details: [
        "Step 1 (00:00): 'thoda sa ghee' does not specify an exact spoon/gram measurement.",
        "Step 3 (00:10): 'jab color badal jaye' is a visual cue without an exact minute count.",
        "Step 4 (00:15): 'andaaz se sugar' and 'thoda sa elaichi powder' have no exact quantities.",
        "Carrots and milk quantities were not spoken aloud.",
      ],
    },
    transcriptSegments: [
      { start_time: "00:00", text: "Kadhai mein thoda sa ghee garam karein." },
      { start_time: "00:05", text: "Ab kaddukas ki hui carrots daal kar achhe se bhunein." },
      { start_time: "00:10", text: "Jab color badal jaye toh isme milk daal dein." },
      { start_time: "00:15", text: "Andaaz se sugar aur thoda sa elaichi powder milayein." },
    ],
  },
};

export function getApiBaseUrl(): string | null {
  const raw = process.env.NEXT_PUBLIC_API_BASE_URL?.trim().replace(/\/+$/, "");
  if (!raw || raw.includes("replace-me")) {
    return null;
  }
  return raw;
}

export async function fetchRecipeStatus(recipeId: string): Promise<JobSummary> {
  const apiBase = getApiBaseUrl();
  if (!apiBase) {
    const mock = MOCK_JOBS.find((job) => job.recipeId === recipeId);
    if (!mock) {
      throw new Error(`No mock job found for ${recipeId}.`);
    }
    return mock;
  }

  const response = await fetch(`${apiBase}/recipes/${encodeURIComponent(recipeId)}/status`, {
    cache: "no-store",
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(payload?.message ?? `Status request failed (${response.status}).`);
  }
  return {
    recipeId: payload.recipeId,
    jobId: payload.jobId ?? "J001",
    title: payload.title ?? `Recipe ${recipeId}`,
    status: payload.status ?? "PENDING",
    updatedAt: payload.updatedAt ?? new Date().toISOString(),
    error: payload.error ?? null,
  };
}

export async function fetchRecipeDetail(recipeId: string): Promise<RecipeDetailResponse> {
  const apiBase = getApiBaseUrl();
  if (!apiBase) {
    return MOCK_RECIPES[recipeId] ?? { ...MOCK_RECIPES.R001, recipeId };
  }

  const response = await fetch(`${apiBase}/recipes/${encodeURIComponent(recipeId)}`, {
    cache: "no-store",
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(payload?.message ?? `Recipe request failed (${response.status}).`);
  }

  const steps: RecipeStep[] = Array.isArray(payload.recipe?.steps) ? payload.recipe.steps : [];
  return {
    recipeId: payload.recipeId,
    version: payload.version ?? "V01",
    status: payload.status ?? "COMPLETED",
    approved: Boolean(payload.approved),
    confidence: payload.confidence ?? "medium",
    recipe: payload.recipe,
    transcriptSegments: steps.map((step) => ({
      start_time: step.timestamp ?? "00:00",
      text: step.instruction,
    })),
  };
}

export async function submitRecipeReview(
  recipeId: string,
  recipe: RecipeData,
  approved: boolean,
): Promise<{ version: string; status: string; approved: boolean }> {
  const apiBase = getApiBaseUrl();
  if (!apiBase) {
    return {
      version: "V02",
      status: approved ? "APPROVED" : "REVIEWED",
      approved,
    };
  }

  const response = await fetch(`${apiBase}/recipes/${encodeURIComponent(recipeId)}/review`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ ...recipe, approved }),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(payload?.message ?? `Review save failed (${response.status}).`);
  }
  return {
    version: payload.version ?? "V02",
    status: payload.status ?? (approved ? "APPROVED" : "REVIEWED"),
    approved: Boolean(payload.approved),
  };
}
