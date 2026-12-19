<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import Icon from "../components/StudentIcon.vue";
import Workbench from "./Workbench.vue";
import {
  studentRequest,
  sourceUrl,
  type Account,
  type CourseOption,
  type CurriculumOption,
  type DraftRow,
  type ImportDraft,
  type Progress,
} from "../api/student";
import {
  getPersonalWorkspace,
  editPersonalWorkspace,
  saveCourseBatch,
  type PersonalWorkspace,
} from "../api/client";
import "../student.css";

type Page = "overview" | "courses" | "import" | "sources" | "settings" | "chat";
const account = ref<Account | null>(null),
  ready = ref(false),
  busy = ref(false),
  loading = ref(false);
const authMode = ref<"login" | "register">("login"),
  username = ref(""),
  password = ref(""),
  repeatPassword = ref(""),
  displayName = ref("");
const options = ref<CurriculumOption[]>([]),
  year = ref(2025),
  selected = ref(""),
  page = ref<Page>("overview");
const workspace = ref<PersonalWorkspace | null>(null),
  report = ref<Progress | null>(null),
  catalog = ref<CourseOption[]>([]);
const error = ref(""),
  notice = ref(""),
  filter = ref(""),
  statusFilter = ref("all"),
  draft = ref<ImportDraft | null>(null);
const upload = ref<HTMLInputElement | null>(null),
  preview = ref(""),
  consent = ref(false),
  dragging = ref(false),
  selectedFile = ref<File | null>(null);
const expanded = ref(""),
  deleteCode = ref(""),
  bulkStatus = ref(""),
  mobileMenu = ref(false);
const newCode = ref(""),
  newStatus = ref<"PASSED" | "IN_PROGRESS" | "FAILED">("PASSED"),
  newGrade = ref<number | string>("");
const nav = [
  { id: "overview" as Page, label: "学分总览", icon: "ChartPie" },
  { id: "import" as Page, label: "导入课表", icon: "ScanLine" },
  { id: "courses" as Page, label: "我的课程", icon: "BookOpen" },
  { id: "chat" as Page, label: "学业规划", icon: "Sparkles" },
  { id: "sources" as Page, label: "培养方案", icon: "Files" },
];
const titles: Record<Page, string> = {
  overview: "学分总览",
  courses: "我的课程",
  import: "导入课表",
  sources: "培养方案",
  settings: "账号与专业",
  chat: "学业规划",
};
const yearOptions = computed(() =>
  options.value.filter((o) => o.key.cohort === year.value),
);
const current = computed(() =>
  options.value.find(
    (o) => o.key.curriculum_id === account.value?.curriculum_id,
  ),
);
const primary = computed(
  () => report.value?.modules.filter((m) => !m.nested) || [],
);
const records = computed(() =>
  (workspace.value?.records || []).filter(
    (c) =>
      (statusFilter.value === "all" || c.status === statusFilter.value) &&
      `${c.code} ${c.name}`.toLowerCase().includes(filter.value.toLowerCase()),
  ),
);
const searched = computed(() =>
  catalog.value
    .filter((c) =>
      `${c.code} ${c.name}`.toLowerCase().includes(filter.value.toLowerCase()),
    )
    .slice(0, 70),
);
const courseMap = computed(
  () => new Map(catalog.value.map((c) => [c.code, c])),
);
const progressPercent = computed(() =>
  report.value?.course_required
    ? Math.min(
        100,
        Math.round((report.value.earned / report.value.course_required) * 100),
      )
    : 0,
);
const donutStyle = computed(() => ({
  background: `conic-gradient(#258d78 0 ${progressPercent.value}%, #e8eee9 ${progressPercent.value}% 100%)`,
}));
const statusLabel: Record<string, string> = {
  PASSED: "已通过",
  IN_PROGRESS: "在修",
  FAILED: "未通过",
  UNKNOWN: "请确认状态",
};
const selectedRows = computed(
  () => draft.value?.rows.filter((r) => r.selected) || [],
);
const draftValid = computed(
  () =>
    selectedRows.value.length > 0 &&
    selectedRows.value.every((r) => r.code && r.status !== "UNKNOWN") &&
    new Set(selectedRows.value.map((r) => r.code)).size ===
      selectedRows.value.length,
);
let loadGeneration = 0;

function go(next: Page) {
  page.value = next;
  mobileMenu.value = false;
  error.value = "";
  filter.value = "";
  if (next !== "chat" && account.value) void refresh();
}
function identityScope(a: Account) {
  sessionStorage.setItem(
    "pathpilot-account-scope",
    a.id + ":" + a.curriculum_id,
  );
  sessionStorage.removeItem("local-workspace");
  sessionStorage.removeItem("pathpilot-dev-token");
}
async function refresh() {
  const generation = ++loadGeneration;
  loading.value = true;
  try {
    const [w, r, c] = await Promise.all([
      getPersonalWorkspace(),
      studentRequest<Progress>("/progress"),
      studentRequest<CourseOption[]>("/courses"),
    ]);
    if (generation !== loadGeneration) return;
    workspace.value = w;
    report.value = r;
    catalog.value = c;
  } catch (e) {
    if (generation === loadGeneration)
      error.value = e instanceof Error ? e.message : "读取失败";
  } finally {
    if (generation === loadGeneration) loading.value = false;
  }
}
async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await action();
  } catch (e) {
    error.value = e instanceof Error ? e.message : "操作失败，请重试";
  } finally {
    busy.value = false;
  }
}
async function authenticate() {
  await run(async () => {
    if (
      authMode.value === "register" &&
      password.value !== repeatPassword.value
    )
      throw new Error("两次输入的密码不一致");
    const a = await studentRequest<Account>(
      authMode.value === "login" ? "/login" : "/register",
      "POST",
      {
        username: username.value,
        password: password.value,
        ...(authMode.value === "register"
          ? { display_name: displayName.value, curriculum_id: selected.value }
          : {}),
      },
    );
    account.value = a;
    identityScope(a);
    password.value = "";
    repeatPassword.value = "";
    page.value = "overview";
    await refresh();
  });
}
function clearIdentity() {
  ++loadGeneration;
  account.value = null;
  workspace.value = null;
  report.value = null;
  catalog.value = [];
  draft.value = null;
  page.value = "overview";
  sessionStorage.removeItem("pathpilot-account-scope");
  clearFile();
}
async function logout() {
  await run(async () => {
    await studentRequest("/logout", "POST");
    clearIdentity();
    notice.value = "已安全退出登录";
  });
}
function expired() {
  clearIdentity();
  error.value = "登录已过期，请重新登录。";
}
function selectYear() {
  selected.value = yearOptions.value[0]?.key.curriculum_id || "";
}
async function switchCurriculum() {
  await run(async () => {
    account.value = await studentRequest<Account>("/curriculum", "PUT", {
      curriculum_id: selected.value,
    });
    identityScope(account.value);
    draft.value = null;
    clearFile();
    await refresh();
    notice.value = "已切换培养方案。各专业档案分别保存。";
    page.value = "overview";
  });
}
function clearFile() {
  if (preview.value) URL.revokeObjectURL(preview.value);
  preview.value = "";
  selectedFile.value = null;
  if (upload.value) upload.value.value = "";
}
function pickFile(file?: File) {
  if (!file || busy.value) return;
  error.value = "";
  if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
    error.value = "请选择 PNG、JPG 或 WebP 格式截图";
    return;
  }
  if (file.size > 8 * 1024 * 1024) {
    error.value = "图片不能超过8MB";
    return;
  }
  clearFile();
  selectedFile.value = file;
  preview.value = URL.createObjectURL(file);
  draft.value = null;
}
function dropped(event: DragEvent) {
  dragging.value = false;
  pickFile(event.dataTransfer?.files[0]);
}
async function recognize() {
  await run(async () => {
    if (!selectedFile.value || !consent.value) return;
    draft.value = await studentRequest<ImportDraft>(
      "/recognize",
      "POST",
      selectedFile.value,
    );
    notice.value = draft.value.rows.length
      ? `识别到 ${draft.value.rows.length} 门课程，请核对后导入。`
      : "未识别到课程，请换一张清晰截图，或使用手动录入。";
  });
}
function applyBulk() {
  if (draft.value && bulkStatus.value)
    draft.value.rows
      .filter((r) => r.selected)
      .forEach((r) => {
        r.status = bulkStatus.value as DraftRow["status"];
        r.grade = null;
      });
}
async function saveDraft() {
  await run(async () => {
    if (!draft.value || !draftValid.value)
      throw new Error("请逐项匹配课程、确认修读状态，并去除重复课程");
    const d = draft.value;
    if (d.curriculum.curriculum_id !== account.value?.curriculum_id)
      throw new Error("专业已变化，请重新识别截图");
    await saveCourseBatch(
      d.curriculum,
      d.state_version,
      selectedRows.value.map((r) => ({
        code: r.code,
        status: r.status as "PASSED" | "FAILED" | "IN_PROGRESS",
        ...(r.grade !== null && r.status !== "IN_PROGRESS"
          ? { grade: r.grade }
          : {}),
      })),
    );
    const count = selectedRows.value.length;
    draft.value = null;
    clearFile();
    await refresh();
    page.value = "overview";
    notice.value = `已保存 ${count} 门课程，学分进度已更新。`;
  });
}
async function addCourse() {
  await run(async () => {
    if (!workspace.value || !newCode.value) throw new Error("请先选择课程");
    await saveCourseBatch(
      workspace.value.curriculum,
      workspace.value.state_version,
      [
        {
          code: newCode.value,
          status: newStatus.value,
          ...(newGrade.value !== "" && newStatus.value !== "IN_PROGRESS"
            ? { grade: Number(newGrade.value) }
            : {}),
        },
      ],
    );
    newCode.value = "";
    newGrade.value = "";
    await refresh();
    notice.value = "课程已保存，同一课程仅统计一次。";
  });
}
async function removeCourse() {
  await run(async () => {
    if (!workspace.value) return;
    await editPersonalWorkspace(
      "/records/" + encodeURIComponent(deleteCode.value),
      "DELETE",
      { state_version: workspace.value.state_version },
    );
    deleteCode.value = "";
    await refresh();
    notice.value = "已删除课程记录";
  });
}
async function updateStatus(code: string, status: string) {
  await run(async () => {
    if (!workspace.value) return;
    await editPersonalWorkspace("/records/" + encodeURIComponent(code), "PUT", {
      state_version: workspace.value.state_version,
      status,
      grade: null,
    });
    await refresh();
    notice.value = "修读状态已更新";
  });
}
async function completeness() {
  await run(async () => {
    if (!workspace.value) return;
    await editPersonalWorkspace("/completeness", "PUT", {
      state_version: workspace.value.state_version,
      curriculum: workspace.value.curriculum,
      status: workspace.value.records.some((r) => r.status === "PASSED")
        ? "DECLARED_COMPLETE"
        : "NO_PASSES",
    });
    await refresh();
    notice.value = "已记录你的完整性确认";
  });
}
function exportData() {
  if (!report.value || !workspace.value) return;
  const blob = new Blob(
    [
      JSON.stringify(
        {
          exported_at: new Date().toISOString(),
          curriculum: report.value.curriculum,
          records: workspace.value.records,
          progress: report.value,
        },
        null,
        2,
      ),
    ],
    { type: "application/json" },
  );
  const url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = `智辅学分报告-${report.value.curriculum.cohort}.json`;
  a.click();
  URL.revokeObjectURL(url);
  notice.value = "已导出学分报告";
}
onMounted(async () => {
  window.addEventListener("pathpilot-session-expired", expired);
  try {
    options.value = await studentRequest<CurriculumOption[]>("/curricula");
    selectYear();
    try {
      account.value = await studentRequest<Account>("/me");
      identityScope(account.value);
      await refresh();
    } catch {
      /* Signed-out visitors see the login form. */
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : "连接失败";
  } finally {
    ready.value = true;
  }
});
onUnmounted(() => {
  window.removeEventListener("pathpilot-session-expired", expired);
  clearFile();
});
</script>

<template>
  <div class="student-app">
    <div v-if="!ready" class="student-loading" role="status">
      <span class="student-spinner"></span>正在打开智辅…
    </div>
    <main v-else-if="!account" class="auth-layout">
      <section class="auth-story">
        <a class="student-logo" href="/"
          ><span class="logo-symbol"><Icon name="Compass" :size="25" /></span
          ><strong>智辅<span>PathPilot</span></strong></a
        >
        <div class="auth-story-content">
          <span class="student-kicker">UIBE · YOUR ACADEMIC COMPANION</span>
          <h1>每一份努力，<br />都离目标更近。</h1>
          <p>从一张课表开始，看清已修学分，<br />找到下一步的学习方向。</p>
          <div class="auth-illustration" aria-hidden="true">
            <div class="mini-donut">
              <Icon name="GraduationCap" :size="40" />
            </div>
            <div class="illustration-note">
              <span class="green-dot"></span>已修课程，清晰可见
            </div>
            <div class="illustration-line"><span></span><i></i><b></b></div>
            <div class="illustration-caption">认识进度，也看见可能。</div>
          </div>
        </div>
        <footer>
          对外经济贸易大学 · 人工智能与数据科学学院<br /><span
            >2024 / 2025 级 · 学生课程项目，非学校官方系统</span
          >
        </footer>
      </section>
      <section class="auth-form-area">
        <div class="auth-form-wrap">
          <span class="student-kicker">从这里，开始你的规划</span>
          <h2>{{ authMode === "login" ? "欢迎回来" : "建立你的学业档案" }}</h2>
          <p class="student-muted">
            {{
              authMode === "login"
                ? "登录后继续查看你的课程与学分进度。"
                : "独立账号保存课程，随时回到自己的学习进度。"
            }}
          </p>
          <div class="auth-tabs">
            <button
              :class="{ active: authMode === 'login' }"
              @click="
                authMode = 'login';
                error = '';
              "
              :disabled="busy"
            >
              登录</button
            ><button
              :class="{ active: authMode === 'register' }"
              @click="
                authMode = 'register';
                error = '';
              "
              :disabled="busy"
            >
              注册
            </button>
          </div>
          <form @submit.prevent="authenticate" class="student-form">
            <label v-if="authMode === 'register'"
              >怎么称呼你<input
                v-model="displayName"
                required
                maxlength="40"
                autocomplete="nickname"
                placeholder="输入昵称"
            /></label>
            <label
              >用户名<input
                v-model="username"
                required
                minlength="3"
                maxlength="40"
                pattern="[A-Za-z0-9_.\-]{3,40}"
                autocomplete="username"
                placeholder="3–40位字母、数字或下划线"
            /></label>
            <label
              >密码<input
                v-model="password"
                type="password"
                required
                minlength="8"
                maxlength="128"
                :autocomplete="
                  authMode === 'login' ? 'current-password' : 'new-password'
                "
                placeholder="至少8位"
            /></label>
            <template v-if="authMode === 'register'"
              ><label
                >确认密码<input
                  v-model="repeatPassword"
                  type="password"
                  required
                  minlength="8"
                  maxlength="128"
                  autocomplete="new-password"
                  placeholder="再次输入密码"
              /></label>
              <div class="student-field-row">
                <label
                  >入学年份<select v-model="year" @change="selectYear">
                    <option :value="2024">2024 级</option>
                    <option :value="2025">2025 级</option>
                  </select></label
                ><label class="grow"
                  >专业 / 培养项目<select v-model="selected" required>
                    <option
                      v-for="o in yearOptions"
                      :key="o.key.curriculum_id"
                      :value="o.key.curriculum_id"
                    >
                      {{ o.name }}{{ o.track ? " · " + o.track : "" }}
                    </option>
                  </select></label
                >
              </div>
            </template>
            <p v-if="error" class="student-error" role="alert">{{ error }}</p>
            <p v-if="notice" class="student-success" role="status">
              {{ notice }}
            </p>
            <button
              class="student-button primary wide"
              :disabled="busy || !options.length"
              type="submit"
            >
              {{
                busy
                  ? "正在处理…"
                  : authMode === "login"
                    ? "登录智辅"
                    : "注册并开始"
              }}<Icon name="ArrowRight" :size="18" />
            </button>
          </form>
          <p class="auth-footnote">
            账号仅用于本项目，与学校统一身份认证无关。<br />请勿使用学校教务系统的密码。
          </p>
        </div>
      </section>
    </main>
    <template v-else-if="page === 'chat'"
      ><div class="student-chat-back">
        <button class="student-button" @click="go('overview')">
          <Icon name="ArrowLeft" :size="16" />返回学分总览
        </button>
      </div>
      <Workbench :key="account.id + account.curriculum_id" student-mode
    /></template>
    <div v-else class="student-shell">
      <button
        v-if="mobileMenu"
        class="student-backdrop"
        aria-label="关闭导航"
        @click="mobileMenu = false"
      ></button>
      <aside class="student-sidebar" :class="{ open: mobileMenu }">
        <a href="#" class="student-logo" @click.prevent="go('overview')"
          ><span class="logo-symbol"><Icon name="Compass" :size="25" /></span
          ><strong>智辅<span>PathPilot</span></strong></a
        >
        <p class="sidebar-caption">你的学业，清晰有方向</p>
        <nav aria-label="主要导航">
          <button
            v-for="item in nav"
            :key="item.id"
            :class="{ active: page === item.id }"
            :aria-current="page === item.id ? 'page' : undefined"
            @click="go(item.id)"
          >
            <Icon :name="item.icon" :size="19" />{{ item.label
            }}<span v-if="item.id === 'import'" class="nav-new">AI</span>
          </button>
        </nav>
        <div class="sidebar-tip">
          <span class="student-kicker">小小一步</span
          ><strong>先把课表交给我们</strong>
          <p>上传、核对、确认。<br />让已修学分一目了然。</p>
          <button @click="go('import')">
            开始导入 <Icon name="ArrowUpRight" :size="16" />
          </button>
        </div>
        <div class="sidebar-school">
          <Icon name="GraduationCap" :size="22" />
          <div>对外经济贸易大学<small>人工智能与数据科学学院</small></div>
        </div>
        <button
          class="sidebar-user"
          @click="
            selected = account.curriculum_id;
            year = current?.key.cohort || 2025;
            go('settings');
          "
        >
          <span class="student-avatar">{{
            account.display_name.slice(0, 1)
          }}</span
          ><span>{{ account.display_name }}<small>账号与专业设置</small></span
          ><Icon name="Settings" :size="17" />
        </button>
      </aside>
      <div class="student-main">
        <header class="student-topbar">
          <div>
            <button
              class="student-mobile-toggle"
              aria-label="打开导航"
              @click="mobileMenu = true"
            >
              <Icon name="Menu" /></button
            ><span>我的学业</span><span class="crumb">/</span
            ><strong>{{ titles[page] }}</strong>
          </div>
          <div class="topbar-right">
            <span class="green-dot"></span><span>个人学业工作台</span
            ><button
              class="student-icon-button"
              aria-label="刷新数据"
              title="刷新数据"
              :disabled="loading || busy"
              @click="refresh"
            >
              <Icon name="RefreshCw" :size="17" />
            </button>
          </div>
        </header>
        <main class="student-content" :aria-busy="busy || loading">
          <div v-if="error" class="student-alert error" role="alert">
            <Icon name="CircleAlert" :size="18" /><span>{{ error }}</span
            ><button aria-label="关闭错误" @click="error = ''">
              <Icon name="X" :size="16" />
            </button>
          </div>
          <div v-if="notice" class="student-alert success" role="status">
            <Icon name="CheckCircle2" :size="18" /><span>{{ notice }}</span
            ><button aria-label="关闭提示" @click="notice = ''">
              <Icon name="X" :size="16" />
            </button>
          </div>
          <div class="student-page-heading">
            <div>
              <span class="student-kicker"
                >{{ current?.key.cohort }} 级 · {{ current?.name }}</span
              >
              <h1>
                {{
                  page === "overview"
                    ? account.display_name + "，你的每一步都算数。"
                    : titles[page]
                }}
              </h1>
              <p>
                {{
                  page === "overview"
                    ? "看见已完成的积累，也找到下一阶段的重点。"
                    : page === "import"
                      ? "把截图变成课程记录，确认后自动更新学分。"
                      : page === "courses"
                        ? "已通过、在修、未通过，每门课程都有清晰的状态。"
                        : page === "sources"
                          ? "按入学年份与专业匹配，所有学分要求均可查看原文。"
                          : "专业与培养方向决定学分要求，请与你的实际档案保持一致。"
                }}
              </p>
            </div>
            <button
              v-if="page === 'overview'"
              class="student-button primary"
              @click="go('import')"
            >
              <Icon name="Plus" :size="18" />导入课程
            </button>
          </div>

          <template v-if="page === 'overview'">
            <div class="overview-grid">
              <section class="student-card credit-hero">
                <div class="card-heading">
                  <h2>课程学分进度</h2>
                  <span class="student-chip">个人自查</span>
                </div>
                <div class="credit-hero-body">
                  <div
                    class="credit-donut"
                    :style="donutStyle"
                    role="img"
                    :aria-label="`课程学分已完成${progressPercent}%`"
                  >
                    <div>
                      <strong>{{
                        report?.course_required ? progressPercent + "%" : "—"
                      }}</strong
                      ><span>课程学分进度</span>
                    </div>
                  </div>
                  <div class="credit-numbers">
                    <p>
                      <span class="legend-dot green"></span>已通过
                      <strong
                        >{{ report?.earned ?? 0 }}<small> 学分</small></strong
                      >
                    </p>
                    <p>
                      <span class="legend-dot gold"></span>正在修读
                      <strong
                        >{{ report?.in_progress ?? 0
                        }}<small> 学分</small></strong
                      >
                    </p>
                    <p>
                      <span class="legend-dot gray"></span>课程要求
                      <strong
                        >{{ report?.course_required ?? "待核验"
                        }}<small v-if="report?.course_required">
                          学分</small
                        ></strong
                      >
                    </p>
                  </div>
                </div>
                <p class="chart-footnote">
                  只统计确认通过的课程；在修与实践学分不计入环图。各模块超修学分不能自动抵扣其他模块。
                </p>
              </section>
              <section class="student-card next-step">
                <span class="student-kicker">下一步 · 更有方向</span>
                <h2>
                  {{
                    workspace?.records.length
                      ? "看看还有哪些模块待完成"
                      : "从你的第一张课表开始"
                  }}
                </h2>
                <p>{{ report?.summary || "正在读取你的学业档案…" }}</p>
                <button
                  class="student-button"
                  @click="go(workspace?.records.length ? 'courses' : 'import')"
                >
                  {{
                    workspace?.records.length ? "管理我的课程" : "上传课表截图"
                  }}<Icon name="ArrowRight" :size="17" />
                </button>
                <div class="next-step-decoration" aria-hidden="true">
                  <Icon name="Sprout" :size="75" />
                </div>
              </section>
            </div>
            <section class="module-section">
              <div class="section-heading">
                <div>
                  <h2>每个模块，还差多少？</h2>
                  <p>点击模块展开细分要求，查看缺口与课程归属。</p>
                </div>
                <button
                  class="student-text-button"
                  @click="exportData"
                  :disabled="!report"
                >
                  导出报告<Icon name="Download" :size="16" />
                </button>
              </div>
              <div class="module-grid">
                <article
                  v-for="(m, i) in primary"
                  :key="m.name"
                  class="student-card module-card"
                >
                  <div class="module-card-title">
                    <span class="module-icon" :class="'tone-' + i"
                      ><Icon
                        :name="
                          ['Globe2', 'BookOpen', 'BrainCircuit'][i] ||
                          'BookOpen'
                        "
                        :size="22" /></span
                    ><span
                      class="student-chip"
                      :class="{ complete: m.status === 'met' }"
                      >{{
                        m.required === null
                          ? "要求待核验"
                          : m.status === "met"
                            ? "数量已满足"
                            : m.status === "gap"
                              ? "尚未修满"
                              : "待完成 · 估算"
                      }}</span
                    >
                  </div>
                  <h3>{{ m.name }}</h3>
                  <div class="module-score">
                    <strong>{{ m.earned }}</strong
                    ><span>/ {{ m.required ?? "—" }} 学分</span>
                  </div>
                  <div class="student-progress">
                    <span
                      :style="{
                        width:
                          (m.required
                            ? Math.min(100, (m.earned / m.required) * 100)
                            : 0) + '%',
                      }"
                    ></span>
                  </div>
                  <p>
                    {{
                      m.remaining === null
                        ? "请结合原文核对该模块要求"
                        : m.remaining
                          ? "还需 " + m.remaining + " 学分"
                          : "已达到该类学分数量要求"
                    }}<span v-if="m.in_progress">
                      · 在修 {{ m.in_progress }}</span
                    >
                  </p>
                  <button
                    class="module-expand"
                    :aria-expanded="expanded === m.name"
                    @click="expanded = expanded === m.name ? '' : m.name"
                  >
                    {{ expanded === m.name ? "收起模块明细" : "查看模块明细"
                    }}<Icon
                      :name="expanded === m.name ? 'ChevronUp' : 'ChevronDown'"
                      :size="16"
                    />
                  </button>
                </article>
              </div>
              <section v-if="expanded" class="student-card module-detail">
                <div class="card-heading">
                  <h3>{{ expanded }} · 细分要求</h3>
                  <a
                    v-if="primary.find((m) => m.name === expanded)?.evidence"
                    :href="
                      sourceUrl(
                        primary.find((m) => m.name === expanded)!.evidence!,
                      )
                    "
                    target="_blank"
                    rel="noopener"
                    >查看培养方案原文 ↗</a
                  >
                </div>
                <div
                  v-for="m in report?.modules.filter(
                    (m) => m.nested && m.category === expanded,
                  )"
                  :key="m.name"
                  class="module-detail-row"
                >
                  <span
                    >{{ m.name
                    }}<small v-if="!m.mapped_courses"
                      >课程归属尚待核验</small
                    ></span
                  >
                  <div class="student-progress">
                    <span
                      :style="{
                        width:
                          (m.required
                            ? Math.min(100, (m.earned / m.required) * 100)
                            : 0) + '%',
                      }"
                    ></span>
                  </div>
                  <strong>{{ m.earned }} / {{ m.required ?? "—" }}</strong
                  ><span>{{
                    m.remaining === null
                      ? "待核验"
                      : m.remaining
                        ? "还差 " + m.remaining
                        : "数量已满足"
                  }}</span
                  ><a
                    v-if="m.evidence"
                    :href="sourceUrl(m.evidence)"
                    target="_blank"
                    rel="noopener"
                    :aria-label="m.name + '原文'"
                    >原文 ↗</a
                  >
                </div>
                <p class="student-muted">
                  细分模块是大类内的要求，不与大类重复相加。未映射课程与替代规则请结合原文核对。
                </p>
              </section>
            </section>
            <section class="student-card review-note">
              <Icon name="Info" :size="22" />
              <div>
                <h3>关于这份进度</h3>
                <ul>
                  <li v-for="note in report?.notes" :key="note">{{ note }}</li>
                </ul>
                <button
                  v-if="
                    report &&
                    ['MISSING', 'PARTIAL'].includes(report.completeness)
                  "
                  class="student-text-button"
                  @click="completeness"
                  :disabled="busy"
                >
                  {{
                    workspace?.records.some((r) => r.status === "PASSED")
                      ? "我已录入全部已修课程，确认记录完整"
                      : "我确认目前尚无已通过的课程"
                  }}<Icon name="Check" :size="16" />
                </button>
              </div>
            </section>
          </template>

          <template v-if="page === 'import'">
            <div class="import-steps">
              <span class="active"><b>1</b>上传截图</span><i></i
              ><span :class="{ active: draft }"><b>2</b>核对课程</span><i></i
              ><span><b>3</b>更新学分</span>
            </div>
            <section class="student-card import-card">
              <div
                class="upload-zone"
                :class="{ dragging }"
                @dragover.prevent="dragging = true"
                @dragleave="dragging = false"
                @drop.prevent="dropped"
              >
                <input
                  ref="upload"
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  class="visually-hidden"
                  aria-label="上传课程表或成绩单截图"
                  @change="
                    pickFile(($event.target as HTMLInputElement).files?.[0])
                  "
                /><img
                  v-if="preview"
                  :src="preview"
                  class="upload-preview"
                  alt="待识别的课程截图预览"
                /><template v-else
                  ><div class="upload-symbol">
                    <Icon name="ImagePlus" :size="32" />
                  </div>
                  <h2>把课程表或成绩单拖到这里</h2>
                  <p>支持 PNG、JPG、WebP，单张不超过 8MB</p></template
                ><button
                  class="student-button"
                  @click="upload?.click()"
                  :disabled="busy"
                >
                  {{ preview ? "重新选择图片" : "选择截图" }}</button
                ><span v-if="selectedFile" class="student-muted">{{
                  selectedFile.name
                }}</span>
              </div>
              <div class="upload-info">
                <h3><Icon name="ScanLine" :size="20" />识别之前，你需要知道</h3>
                <p>
                  课表可以识别选课，但不能证明课程已经通过。识别后请核对每门课的状态。
                </p>
                <p>
                  建议裁剪掉姓名、学号等无关信息。图片仅用于本次识别，不保存到项目数据库。
                </p>
                <label class="student-checkbox"
                  ><input
                    v-model="consent"
                    type="checkbox"
                  />同意识别本图中的课程。服务端使用本地
                  OCR，配置云端视觉模型时会将图片发送至该服务。</label
                ><button
                  class="student-button primary wide"
                  :disabled="!selectedFile || !consent || busy"
                  @click="recognize"
                >
                  <span v-if="busy" class="student-spinner"></span
                  ><Icon v-else name="Sparkles" :size="18" />{{
                    busy ? "正在识别，请稍候…" : "开始识别"
                  }}</button
                ><button class="student-text-button" @click="go('courses')">
                  也可以手动添加课程<Icon name="ArrowRight" :size="16" />
                </button>
              </div>
            </section>
            <section v-if="draft" class="student-card draft-card">
              <div class="section-heading">
                <div>
                  <h2>核对识别结果</h2>
                  <p>
                    {{
                      draft.document_type === "timetable"
                        ? "这是课表，请手动确认课程是否已通过。"
                        : "请核对课程匹配、成绩及修读状态。"
                    }}
                    未勾选的课程不会导入。
                  </p>
                </div>
                <span class="student-chip"
                  >{{ selectedRows.length }} 门待导入</span
                >
              </div>
              <div class="student-field-row draft-toolbar">
                <label
                  >批量设置已勾选课程<select v-model="bulkStatus">
                    <option value="">选择修读状态</option>
                    <option value="PASSED">已通过</option>
                    <option value="IN_PROGRESS">正在修读</option>
                    <option value="FAILED">未通过</option>
                  </select></label
                ><button
                  class="student-button"
                  @click="applyBulk"
                  :disabled="!bulkStatus || busy"
                >
                  应用状态
                </button>
              </div>
              <div class="student-table-wrap">
                <table class="student-table">
                  <thead>
                    <tr>
                      <th>导入</th>
                      <th>截图识别</th>
                      <th>对应培养方案课程</th>
                      <th>修读状态</th>
                      <th>成绩</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="(r, i) in draft.rows" :key="i">
                      <td>
                        <input
                          v-model="r.selected"
                          type="checkbox"
                          :aria-label="'导入 ' + r.name"
                        />
                      </td>
                      <td>
                        {{ r.name
                        }}<small>{{
                          r.recognized_code || "未识别到课程号"
                        }}</small>
                      </td>
                      <td>
                        <select
                          v-model="r.code"
                          :aria-label="'匹配课程 ' + (i + 1)"
                        >
                          <option value="">请手动匹配课程</option>
                          <optgroup label="可能匹配">
                            <option
                              v-for="code in r.options"
                              :key="code"
                              :value="code"
                            >
                              {{ courseMap.get(code)?.name }} · {{ code }}
                            </option>
                          </optgroup>
                          <optgroup label="全部课程">
                            <option
                              v-for="c in catalog"
                              :key="c.code"
                              :value="c.code"
                            >
                              {{ c.name }} · {{ c.code }}
                            </option>
                          </optgroup></select
                        ><small v-if="r.code"
                          >{{ courseMap.get(r.code)?.credits ?? "未知" }} 学分 ·
                          {{ courseMap.get(r.code)?.category }}</small
                        >
                      </td>
                      <td>
                        <select
                          v-model="r.status"
                          :aria-label="'修读状态 ' + (i + 1)"
                          @change="r.grade = null"
                        >
                          <option value="UNKNOWN">请确认状态</option>
                          <option value="PASSED">已通过</option>
                          <option value="IN_PROGRESS">在修</option>
                          <option value="FAILED">未通过</option>
                        </select>
                      </td>
                      <td>
                        <input
                          v-model.number="r.grade"
                          type="number"
                          min="0"
                          max="100"
                          :disabled="r.status === 'IN_PROGRESS'"
                          :aria-label="'成绩 ' + (i + 1)"
                          placeholder="选填"
                        />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="draft-footer">
                <p>
                  {{
                    draftValid
                      ? "确认后按培养方案学分计入，重复课程只保留一条记录。"
                      : "请匹配课程、确认状态，并避免同一门课出现多次。"
                  }}
                </p>
                <button
                  class="student-button primary"
                  :disabled="!draftValid || busy"
                  @click="saveDraft"
                >
                  确认导入 {{ selectedRows.length }} 门课程<Icon
                    name="ArrowRight"
                    :size="16"
                  />
                </button>
              </div>
            </section>
          </template>

          <template v-if="page === 'courses'"
            ><section class="student-card">
              <div class="section-heading">
                <div>
                  <h2>课程记录</h2>
                  <p>
                    共 {{ workspace?.records.length || 0 }} 门 ·
                    同一课程代码仅计算一次
                  </p>
                </div>
                <button class="student-button" @click="go('import')">
                  <Icon name="Upload" :size="16" />上传截图
                </button>
              </div>
              <div class="course-filters">
                <label class="search-field"
                  ><Icon name="Search" :size="18" /><input
                    v-model="filter"
                    placeholder="搜索课程名称或课程号"
                    aria-label="搜索课程" /></label
                ><select v-model="statusFilter" aria-label="筛选修读状态">
                  <option value="all">全部状态</option>
                  <option value="PASSED">已通过</option>
                  <option value="IN_PROGRESS">在修</option>
                  <option value="FAILED">未通过</option>
                </select>
              </div>
              <div class="student-table-wrap">
                <table class="student-table">
                  <thead>
                    <tr>
                      <th>课程</th>
                      <th>课程模块</th>
                      <th>学分</th>
                      <th>修读状态</th>
                      <th>成绩</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="c in records" :key="c.code">
                      <td>
                        <strong>{{ c.name || c.code }}</strong
                        ><small>{{ c.code }}</small>
                      </td>
                      <td>{{ courseMap.get(c.code)?.category || "待匹配" }}</td>
                      <td>{{ c.credits ?? "未知" }}</td>
                      <td>
                        <select
                          :value="c.status"
                          :disabled="busy || c.source_type === 'VERIFIED'"
                          :aria-label="c.name + '修读状态'"
                          @change="
                            updateStatus(
                              c.code,
                              ($event.target as HTMLSelectElement).value,
                            )
                          "
                        >
                          <option value="PASSED">已通过</option>
                          <option value="IN_PROGRESS">在修</option>
                          <option value="FAILED">未通过</option>
                        </select>
                      </td>
                      <td>{{ c.grade ?? "—" }}</td>
                      <td>
                        <button
                          class="student-icon-button"
                          :aria-label="'删除 ' + c.name"
                          :disabled="busy || c.source_type === 'VERIFIED'"
                          @click="deleteCode = c.code"
                        >
                          <Icon name="Trash2" :size="16" />
                        </button>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div v-if="!records.length" class="student-empty">
                <Icon name="BookOpen" :size="32" />
                <h3>
                  {{
                    workspace?.records.length
                      ? "没有找到匹配课程"
                      : "还没有课程记录"
                  }}
                </h3>
                <p>
                  {{
                    workspace?.records.length
                      ? "试试其他关键词或筛选条件。"
                      : "上传课表，或在下方手动添加第一门课程。"
                  }}
                </p>
              </div>
            </section>
            <section class="student-card manual-entry">
              <h2>手动添加 / 更新课程</h2>
              <p>
                搜索上方课程名称后，下方选项会同步筛选；课程学分由培养方案提供。
              </p>
              <form class="manual-form" @submit.prevent="addCourse">
                <label class="grow"
                  >课程<select v-model="newCode" required>
                    <option value="">选择课程（可先在上方搜索）</option>
                    <option v-for="c in searched" :key="c.code" :value="c.code">
                      {{ c.name }} · {{ c.code }} · {{ c.credits }} 学分
                    </option>
                  </select></label
                ><label
                  >修读状态<select v-model="newStatus" @change="newGrade = ''">
                    <option value="PASSED">已通过</option>
                    <option value="IN_PROGRESS">在修</option>
                    <option value="FAILED">未通过</option>
                  </select></label
                ><label
                  >百分制成绩<input
                    v-model="newGrade"
                    type="number"
                    min="0"
                    max="100"
                    step="0.1"
                    :disabled="newStatus === 'IN_PROGRESS'"
                    placeholder="选填" /></label
                ><button
                  class="student-button primary"
                  type="submit"
                  :disabled="busy || !newCode"
                >
                  保存课程
                </button>
              </form>
            </section></template
          >

          <template v-if="page === 'sources'"
            ><section class="student-card source-current">
              <span class="student-chip">当前适用方案</span>
              <h2>{{ current?.name }}</h2>
              <p>
                {{ current?.key.cohort }} 级 ·
                {{ current?.track || "普通培养项目" }}
              </p>
              <a
                v-if="current"
                class="student-button"
                :href="sourceUrl(current.source)"
                target="_blank"
                rel="noopener"
                ><Icon name="FileText" :size="18" />查看专业培养方案原文</a
              ><a
                class="student-button"
                :href="
                  sourceUrl({
                    file:
                      current?.key.cohort === 2024
                        ? '2024/02_通识通修部分培养方案.pdf'
                        : '2025/01_通识通修部分培养方案.pdf',
                    page: 1,
                  })
                "
                target="_blank"
                rel="noopener"
                >查看通识通修方案<Icon name="ExternalLink" :size="16"
              /></a>
            </section>
            <div class="section-heading">
              <div>
                <h2>已收录专业与项目</h2>
                <p>
                  2024 级沿用信息学院名称，2025 级为人工智能与数据科学学院。
                </p>
              </div>
            </div>
            <div class="source-grid">
              <article
                v-for="o in options"
                :key="o.key.curriculum_id"
                class="student-card source-tile"
              >
                <span class="student-kicker">{{ o.key.cohort }} 级</span>
                <h3>{{ o.name }}</h3>
                <p>{{ o.track || "普通培养项目" }}</p>
                <a :href="sourceUrl(o.source)" target="_blank" rel="noopener"
                  >查看原文<Icon name="ArrowUpRight" :size="16"
                /></a>
              </article></div
          ></template>
          <template v-if="page === 'settings'"
            ><section class="student-card account-card">
              <h2>我的账号</h2>
              <p>
                {{ account.display_name }}
                <span class="student-muted">@{{ account.username }}</span>
              </p>
              <button class="student-button" @click="logout" :disabled="busy">
                <Icon name="LogOut" :size="16" />退出登录
              </button>
            </section>
            <section class="student-card account-card">
              <h2>年级与专业</h2>
              <p>
                切换后按新培养方案计算。原专业的课程记录独立保留，切换回来即可查看。
              </p>
              <form class="student-form" @submit.prevent="switchCurriculum">
                <label
                  >入学年份<select v-model="year" @change="selectYear">
                    <option :value="2024">2024 级</option>
                    <option :value="2025">2025 级</option>
                  </select></label
                ><label
                  >专业与培养方向<select v-model="selected" required>
                    <option
                      v-for="o in yearOptions"
                      :key="o.key.curriculum_id"
                      :value="o.key.curriculum_id"
                    >
                      {{ o.name }}{{ o.track ? " · " + o.track : "" }}
                    </option>
                  </select></label
                ><button
                  class="student-button primary"
                  type="submit"
                  :disabled="busy || selected === account.curriculum_id"
                >
                  保存培养方案
                </button>
              </form>
            </section></template
          >
          <footer class="student-page-footer">
            智辅 PathPilot · 让学习进度清晰可见<span
              >个人自查结果，正式修读要求以学校培养方案为准</span
            >
          </footer>
        </main>
      </div>
      <div
        v-if="deleteCode"
        class="student-modal-overlay"
        @click.self="deleteCode = ''"
      >
        <section
          class="student-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-title"
        >
          <h2 id="delete-title">删除这门课程记录？</h2>
          <p>
            {{
              courseMap.get(deleteCode)?.name || deleteCode
            }}
            将从档案移除，学分进度会重新计算。
          </p>
          <div>
            <button
              class="student-button"
              @click="deleteCode = ''"
              :disabled="busy"
            >
              取消</button
            ><button
              class="student-button danger"
              @click="removeCourse"
              :disabled="busy"
            >
              确认删除
            </button>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
