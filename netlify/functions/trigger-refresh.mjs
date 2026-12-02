// Every-10-minutes trigger for .github/workflows/refresh.yml. GitHub never started that
// workflow's own cron schedule, so Netlify starts it through the API instead.
// Needs GITHUB_DISPATCH_TOKEN: a fine-grained token with Actions read/write on
// this repo only.
const DISPATCH_URL =
  "https://api.github.com/repos/JakeDawkins/osrs-bingo-team-tracker/actions/workflows/refresh.yml/dispatches";

export default async () => {
  const token = process.env.GITHUB_DISPATCH_TOKEN;
  if (!token) throw new Error("GITHUB_DISPATCH_TOKEN is not set");

  const res = await fetch(DISPATCH_URL, {
    method: "POST",
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "osrs-bingo-refresh",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  if (!res.ok) {
    throw new Error(`GitHub dispatch failed: HTTP ${res.status} ${await res.text()}`);
  }
  console.log("Started refresh workflow");
};

export const config = { schedule: "*/10 * * * *" };
