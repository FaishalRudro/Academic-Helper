export type HealthResponse = {
  status: string;
  message: string;
};

// ── Learning: reading + notebook ─────────────────────────────
export type SubjectInfo = { book_id: string; subject: string; class_name?: string | null };
export type ChaptersResponse = { book_id: string; subject: string; class_name?: string | null; chapters: string[] };
export type ReadingResponse = { book_id: string; subject: string; class_name?: string | null; chapters: string[]; content: string };

export type Note = {
  id: number;
  subject: string;
  chapter?: string | null;
  source_type: "chat" | "reading" | "manual" | string;
  book_id?: string | null;
  content: string;
  created_at?: string | null;
};
export type NoteSubject = { subject: string; count: number };

// ── Exams ────────────────────────────────────────────────────
export type ExamSummary = {
  exam_id: number;
  title?: string;
  subject?: string | null;
  chapter?: string | null;
  class_name?: string | null;
  total_marks: number;
  format: string;
  time_limit_minutes?: number | null;
  created_at?: string | null;
};
// A teacher/admin-authored exam surfaced to a student because it targets
// their class — shown separately in exam mode as a "suggested test".
export type SuggestedExam = ExamSummary & { already_attempted: boolean; attempt_id?: number | null };
export type ExamQuestion = { id: number; type: "mcq" | "written"; prompt: string; options: string[]; marks: number };
export type OcrQuestionDraft = {
  q_type: "mcq" | "written";
  prompt: string;
  options: string[];
  correct_index: number;
  marks: number;
  solution: string;
};
export type ExamDetail = {
  exam_id: number;
  title: string;
  subject?: string | null;
  chapter?: string | null;
  total_marks: number;
  format: string;
  time_limit_minutes?: number | null;
  questions: ExamQuestion[];
};
export type ExamResultItem = {
  question_id: number;
  type: "mcq" | "written" | string;
  prompt: string;
  options: string[];
  correct_option?: number | null;
  marks: number;
  your_choice?: number | null;
  your_answer_text?: string | null;
  awarded_marks?: number | null;
  is_correct?: boolean | null;
  feedback?: string | null;
  solution?: string | null;
};
export type ExamResult = {
  attempt_id: number;
  status: string;
  score?: number | null;
  total_marks: number;
  title: string;
  items: ExamResultItem[];
};

// ── Assistant (weakness) ─────────────────────────────────────
export type WeaknessItem = {
  subject: string;
  chapter?: string | null;
  avg_score: number;
  percent: number;
  attempts: number;
  level: "weak" | "ok" | "strong";
  updated_at?: string | null;
};
export type Recommendation = {
  subject: string;
  chapter?: string | null;
  percent: number;
  level: string;
  action: string;
  message: string;
};

export type UserRole = "super_admin" | "teacher" | "user";

export type UserCreate = {
  name: string;
  email: string;
  password: string;
};

export type TeacherCreate = {
  name: string;
  email: string;
};

export type AcceptInvite = {
  email: string;
  password: string;
};

export type UserLogin = {
  email: string;
  password: string;
};

export type VerifyOTP = {
  email: string;
  otp: string;
};

export type ResendOTP = {
  email: string;
};

export type ForgotPassword = {
  email: string;
};

export type ResetPassword = {
  token: string;
  new_password: string;
};

export type UserResponse = {
  id: number;
  name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  class_name?: string | null;
};

export type ClassInfo = {
  value: string;
  label_bn: string;
  label_en: string;
  book_count: number;
};

export type Token = {
  access_token: string;
  token_type: string;
  user: UserResponse;
};

// No access token field: the JWT lives only in an httpOnly cookie set by the
// Next.js server (see app/api/auth/login/route.ts), never in JS-readable
// state, so it can't be exfiltrated via XSS.
export type AuthSession = {
  user: UserResponse;
};

export type BookInfo = {
  book_id: string;
  book_name: string;
  year: string;
  class_name: string;
  chapter_title: string;
  total_chunks: number;
  ingested_at: string;
};

export type BookListResponse = {
  books: BookInfo[];
  total: number;
  page: number;
  size: number;
};

export type BookIngestResponse = {
  status: "started" | "failed";
  message: string;
};

export type Source = {
  book_name: string;
  year: string;
  class_name: string;
  chapter_title: string;
  relevance_score: number;
  relevance_label: "high" | "medium" | "low";
  context_text?: string;
};

export type ChatRequest = {
  query: string;
  book_id: string | null;
  class_name?: string | null;
  top_k: number;
  session_id?: number;
};

export type ChatResponse = {
  message_id?: number;
  session_id?: number;
  answer: string;
  sources: Source[];
  confidence: "high" | "medium" | "low" | "not_found";
  query_language: "bn" | "en";
  educational_query: string;
  books_searched: string[];
  total_chunks_retrieved: number;
  /** False when only an answer-key entry was found — original question text missing. */
  is_question_text_present?: boolean;
};

export type SessionSummary = {
  id: number;
  user_id: number;
  title: string;
  created_at: string;
  is_pinned: boolean;
};

export type SessionListResponse = {
  total: number;
  page: number;
  size: number;
  sessions: SessionSummary[];
};

export type Feedback = {
  id?: number;
  is_good: boolean | null;
  feedback_text: string | null;
  teacher_name?: string;
};

export type ChatMessage = ChatResponse & {
  id?: number;
  message_id?: number;
  query?: string;
  user_query?: string;
  created_at: string;
  feedbacks?: Feedback[];
  ai_response?: any;
};

export type SessionDetailResponse = {
  id: number;
  user_id: number;
  title: string;
  created_at: string;
  is_pinned: boolean;
  total_messages: number;
  page: number;
  size: number;
  messages: ChatMessage[];
};
