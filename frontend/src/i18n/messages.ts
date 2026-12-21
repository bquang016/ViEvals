export type Locale = "vi" | "en";

export const messages: Record<Locale, Record<string, string>> = {
  vi: {
    appTitle: "ViEvals — Khung Kỹ Thuật Phase 1",
    dr05Notice:
      "Khung giao diện kỹ thuật phục vụ kiểm thử nền tảng (DR-05: Thiết kế visual và component library chính thức đang chờ chốt riêng cùng Mobbin).",
    language: "Ngôn ngữ",
    theme: "Giao diện",
    themeSystem: "Hệ thống",
    themeLight: "Sáng",
    themeDark: "Tối",
    loginTitle: "Đăng nhập cục bộ",
    username: "Tên đăng nhập",
    password: "Mật khẩu",
    loginButton: "Đăng nhập",
    logoutButton: "Đăng xuất",
    signedInAs: "Đã đăng nhập với",
    runSmokeJob: "Chạy Mock Job (execution_jobs)",
    jobStatus: "Trạng thái Mock Job",
    errorPrefix: "Lỗi",
  },
  en: {
    appTitle: "ViEvals — Phase 1 Technical Scaffold",
    dr05Notice:
      "Technical foundation scaffold for smoke verification (DR-05: Official visual design and component library pending Mobbin review).",
    language: "Language",
    theme: "Theme",
    themeSystem: "System",
    themeLight: "Light",
    themeDark: "Dark",
    loginTitle: "Local Login",
    username: "Username",
    password: "Password",
    loginButton: "Sign In",
    logoutButton: "Sign Out",
    signedInAs: "Signed in as",
    runSmokeJob: "Run Mock Job (execution_jobs)",
    jobStatus: "Mock Job Status",
    errorPrefix: "Error",
  },
};
