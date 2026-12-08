"use strict";

const $ = id => document.getElementById(id);
const controls = ["area", "category", "level", "search", "sort"];
let state = {jobs: [], sources: [], checked: "", today: ""};
let view = "all", limit = 25, selected = null, loading = false, networkError = "";
let resumeBusy = false;
const roleSearch = {
  "Product": ["Product Management", "Product Design"],
  "Data & Analytics": ["Data Analyst", "Data Science"],
  "AI & ML": ["Machine Learning", "Data Science"],
  "Cloud & DevOps": ["DevOps"],
  "Backend & Software": ["Software Engineering", "Backend Developer"],
  "Growth & Strategy": ["Growth Strategy"]
};

function boardLinks() {
  const category = $("category").value;
  const profile = state.resume;
  const skillsToRoles = {
    "Data Science": "Data Science", "Machine Learning": "Machine Learning",
    "Product Management": "Product Management", "Analytics": "Data Analyst", "SQL": "Data Analyst",
    "Kubernetes": "DevOps", "Docker": "DevOps", "FastAPI": "Backend Developer", "REST API": "Backend Developer",
    "Figma": "Product Design", "React": "Software Engineering", "Python": "Software Engineering"
  };
  const suggestions = [
    ...(profile?.search_roles || []),
    ...Object.keys(skillsToRoles).filter(skill => profile?.skills.includes(skill)).map(skill => skillsToRoles[skill]),
    ...(profile?.categories || []).flatMap(name => roleSearch[name]?.slice(0, 1) || [])
  ];
  const preferred = roleSearch[category];
  const role = preferred ? suggestions.find(name => preferred.includes(name)) || preferred[0] : suggestions[0];
  const level = $("level").value;
  const onlyInternships = level === "Internship" || (!role && level === "all");
  const keywords = [role, onlyInternships ? "internship" : level === "Entry level" ? "entry level" : ""].filter(Boolean).join(" ");
  const area = $("area").value;
  const city = area === "Bangalore" ? "Bengaluru, Karnataka, India"
    : area === "Noida" ? "Noida, Uttar Pradesh, India" : area === "all" ? "India" : "Delhi NCR";
  const slug = area === "Bangalore" ? "bangalore" : area === "Noida" ? "noida" : area === "all" ? "" : "delhi-ncr";
  const params = new URLSearchParams({
    keywords, location: city
  });
  $("linkedin").href = "https://www.linkedin.com/jobs/search/?" + params;
  const asSlug = value => value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const naukriQuery = keywords ? asSlug(keywords) + "-jobs" : "jobs";
  $("naukri").href = "https://www.naukri.com/" + naukriQuery + (slug ? "-in-" + slug : "");
  const internshalaRoles = {
    "Data Science": "data-science", "Machine Learning": "machine-learning",
    "Data Analyst": "data-analytics", "Product Management": "product-management",
    "Product Design": "ui-ux", "DevOps": "devops", "Backend Developer": "backend-development",
    "Software Engineering": "software-development", "Growth Strategy": "business-development"
  };
  const specialty = internshalaRoles[role];
  const internshipLocation = slug === "delhi-ncr" ? "delhi" : slug;
  const internshipPath = [specialty, "internship", internshipLocation ? "in-" + internshipLocation : ""].filter(Boolean).join("-");
  $("internshala").href = "https://internshala.com/internships/" + (specialty || internshipLocation ? internshipPath + "/" : "");
  $("indeed").href = "https://in.indeed.com/jobs?" + new URLSearchParams({q: keywords, l: city});
  $("board-search").textContent = (keywords || "All roles") + " · " + city;
}

function el(tag, value, cls) {
  const node = document.createElement(tag);
  if (value) node.textContent = value;
  if (cls) node.className = cls;
  return node;
}

async function request(path, data) {
  const response = await fetch(path, data === undefined ? undefined : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  });
  if (!response.ok) throw new Error("Could not complete that request.");
  return response.json();
}

function dateLabel(value, time = false) {
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata", day: "numeric", month: "short",
    ...(time ? {hour: "numeric", minute: "2-digit"} : {})
  }).format(new Date(value));
}

function belongs(job, tab) {
  if (tab === "saved" || tab === "applied") return job.status === tab;
  return job.active && job.status !== "rejected" && (tab !== "today" || job.first_seen.slice(0, 10) === state.today);
}

function local(job, tab) {
  const area = $("area").value;
  const areas = job.areas || [job.area];
  return tab === "saved" || tab === "applied" || area === "all"
    || (area === "NCR" ? areas.includes("Noida") || areas.includes("Rest of NCR") : areas.includes(area));
}

function openDetails(job) {
  selected = job.id;
  $("detail-title").textContent = job.title;
  $("detail-meta").textContent = [job.company, job.location, job.level, job.posted ? "Posted " + dateLabel(job.posted) : null].filter(Boolean).join(" · ");
  $("detail-match").hidden = job.resume_score === undefined;
  $("detail-match").textContent = job.resume_matches?.length
    ? "Skills in your resume: " + job.resume_matches.join(", ") : "No shared skills detected in this listing.";
  $("description").textContent = job.description || "See the employer listing for the full job description.";
  $("status").value = job.status;
  $("notes").value = job.notes;
  $("edit-error").textContent = "";
  $("details").showModal();
}

async function update(job, status, notes) {
  await request("/api/jobs/" + job.id, {status, notes});
  const current = state.jobs.find(item => item.id === job.id);
  if (current) Object.assign(current, {status, notes});
  render();
}

function jobRow(job) {
  const row = el("article", "", "job");
  const info = el("div");
  const title = el("h3");
  const detail = el("button", job.title);
  detail.type = "button";
  detail.onclick = () => openDetails(job);
  title.append(detail);
  const tags = el("div", "", "tags");
  tags.append(el("span", job.resume_score === undefined ? job.score + "/100 fit" : job.resume_score + "/100 resume fit", "tag"),
    el("span", job.level, job.level === "Check experience" ? "attention" : ""),
    el("span", job.category),
    el("span", job.active ? "Employer listing" : "No longer listed", job.active ? "" : "attention"));
  if (job.status === "applied") tags.append(el("span", "Applied", "tag"));
  if (job.first_seen.slice(0, 10) === state.today) tags.append(el("span", "Found today", "tag"));
  info.append(title, el("p", job.company + " · " + job.location, "meta"), tags);
  const actions = el("div", "", "actions");
  const apply = el("a", "Open job ↗", "button");
  apply.href = job.url;
  apply.target = "_blank";
  apply.rel = "noopener noreferrer";
  actions.append(apply);
  if (job.status !== "applied") {
    const save = el("button", "", "save");
    save.type = "button";
    save.title = job.status === "saved" ? "Remove from saved jobs" : "Save job";
    save.setAttribute("aria-label", save.title);
    save.setAttribute("aria-pressed", String(job.status === "saved"));
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", "M6 4h12v17l-6-4-6 4z");
    path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
    save.append(svg);
    save.onclick = async () => {
      save.disabled = true;
      try {
        await update(job, job.status === "saved" ? "new" : "saved", job.notes);
        const next = Array.from($("jobs").children).find(node => node.dataset.jobId === String(job.id));
        (next?.querySelector(".save") || $("tabs").querySelector("[aria-pressed=true]")).focus();
      } catch {
        save.disabled = false;
        $("notice").hidden = false;
        $("notice").textContent = "Could not update this job. Try again.";
      }
    };
    actions.append(save);
  }
  row.dataset.jobId = job.id;
  row.append(info, actions);
  return row;
}

function render() {
  const profile = state.resume;
  const skills = profile?.skills || [];
  $("resume-summary").textContent = profile ? (
    skills.length ? skills.slice(0, 5).join(", ") + (skills.length > 5 ? " +" + (skills.length - 5) + " more" : "")
      : profile.categories.join(", ")
  ) : "No resume added";
  $("resume-upload").textContent = profile ? "Replace resume" : "Add resume";
  $("resume-upload").disabled = $("resume-remove").disabled = resumeBusy;
  $("resume-remove").hidden = !profile;
  $("fit-label").textContent = profile ? "Resume fit" : "Best fit";
  $("refresh").disabled = loading || state.running;
  $("refresh").textContent = loading || state.running ? "Checking jobs…" : "Refresh jobs";
  $("checked").textContent = state.running ? "Checking employer feeds" : state.checked ? "Last checked " + dateLabel(state.checked, true) : "";
  const cats = [...new Set(state.jobs.map(job => job.category))].sort();
  const existing = $("category").value;
  $("category").replaceChildren(new Option("All roles", "all"), ...cats.map(cat => new Option(cat)));
  $("category").value = cats.includes(existing) ? existing : "all";
  boardLinks();
  for (const tab of ["all", "today", "saved", "applied"]) {
    $("count-" + tab).textContent = state.jobs.filter(job => belongs(job, tab) && local(job, tab)).length;
  }
  for (const button of $("tabs").querySelectorAll("button")) button.setAttribute("aria-pressed", String(button.dataset.view === view));
  $("area").disabled = view === "saved" || view === "applied";
  const query = $("search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const jobs = state.jobs.filter(job => belongs(job, view) && local(job, view)
    && ($("category").value === "all" || $("category").value === job.category)
    && ($("level").value === "all" || $("level").value === job.level)
    && query.every(term => [job.title, job.company, job.location, job.category, job.description].join(" ").toLowerCase().includes(term)));
  if ($("sort").value === "fit") jobs.sort((a,b) => profile
    ? b.resume_score - a.resume_score || b.score - a.score
    : Number(b.area === "Noida") - Number(a.area === "Noida")
      || Number(a.level === "Check experience") - Number(b.level === "Check experience") || b.score - a.score);
  $("result-count").textContent = jobs.length + (jobs.length === 1 ? " job" : " jobs");
  $("jobs").replaceChildren(...jobs.slice(0, limit).map(jobRow));
  $("more").hidden = jobs.length <= limit;
  const failed = state.sources.filter(item => item.state !== "OK").length;
  let message = networkError || state.error;
  if (message) message = "Could not refresh jobs. Try again.";
  else if (failed && failed === state.sources.length) message = "No employer feeds could be checked. Previously found jobs are still available.";
  else if (!jobs.length) {
    if (loading || state.running || !state.checked) message = "Checking for live jobs…";
    else if (view === "saved") message = "No saved jobs match this view.";
    else if (view === "applied") message = "No applications match this view.";
    else if (view === "today") message = "No new matches found today.";
    else message = "No jobs match these filters.";
  }
  $("notice").hidden = !message;
  $("notice").textContent = message;
  $("sources").replaceChildren(...(state.sources.length ? state.sources.map(source =>
    el("li", source.name + ": " + (source.state === "OK" ? source.matched + " matches" : source.state + " · " + source.detail))
  ) : [el("li", "Not checked yet")]));
}

async function load(initial = false) {
  const wasRunning = state.running;
  const wasError = networkError;
  try {
    state = await request("/api/jobs");
    networkError = "";
  } catch (error) {
    networkError = error.message;
  }
  if (initial || wasRunning || state.running || wasError !== networkError || state.checked !== lastRenderedCheck) {
    lastRenderedCheck = state.checked;
    render();
  }
}

let lastRenderedCheck = "";
$("resume-upload").onclick = () => $("resume-file").click();

function resumeMessage(value) {
  $("resume-message").textContent = value;
  $("resume-message").hidden = !value;
}

$("resume-file").onchange = async () => {
  const file = $("resume-file").files[0];
  $("resume-file").value = "";
  if (!file) return;
  if (file.size > 5 * 1024 * 1024) {
    resumeMessage("Choose a resume under 5 MB.");
    return;
  }
  resumeBusy = true;
  resumeMessage("Reading resume…");
  render();
  try {
    const ext = file.name.split(".").pop().toLowerCase();
    if (!["pdf", "docx", "txt"].includes(ext)) throw new Error("Choose a PDF, DOCX or TXT file.");
    const res = await fetch("/api/resume", {
      method: "POST", headers: {"Content-Type": "application/octet-stream", "X-Resume-Type": "resume." + ext},
      body: file
    });
    if (!res.ok) throw new Error((await res.json()).error);
    $("sort").value = "fit";
    await load(true);
    resumeMessage("Resume profile saved on this device.");
  } catch (error) {
    resumeMessage(error.message);
  } finally {
    resumeBusy = false;
    render();
  }
};
$("resume-remove").onclick = async () => {
  resumeBusy = true;
  render();
  try {
    await request("/api/resume/remove", {});
    await load(true);
    resumeMessage("Resume profile removed.");
  } catch (error) {
    resumeMessage(error.message);
  } finally {
    resumeBusy = false;
    render();
  }
};
$("refresh").onclick = async () => {
  loading = true;
  render();
  try {
    await request("/api/refresh", {});
    await load(true);
  } catch (error) {
    networkError = error.message;
  } finally {
    loading = false;
    render();
  }
};
$("tabs").onclick = event => {
  const button = event.target.closest("button");
  if (!button) return;
  view = button.dataset.view;
  limit = 25;
  render();
};
for (const id of controls) $(id).addEventListener(id === "search" ? "input" : "change", () => {
  limit = 25;
  render();
});
$("more").onclick = () => { limit += 25; render(); };
$("edit").onsubmit = async event => {
  event.preventDefault();
  const job = state.jobs.find(item => item.id === selected);
  const submit = $("edit").querySelector("button");
  submit.disabled = true;
  try {
    if (!job) throw new Error("This job is no longer available.");
    await update(job, $("status").value, $("notes").value);
    $("details").close();
  } catch (error) {
    $("edit-error").textContent = error.message;
  } finally {
    submit.disabled = false;
  }
};
load(true);
setInterval(load, 3000);
