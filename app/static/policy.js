const pages = {
  terms:["Terms of use","Submit only completed public videos that you own or have permission to download. Respect the rights holder’s licence and the source platform’s terms.","Do not use this service to access restricted material, automate bulk downloads or evade usage limits. Availability and format estimates depend on the source."],
  privacy:["Privacy","The app has no visitor accounts. It sends your link to YouTube for processing. The operator may configure a server-side YouTube session. Thumbnail requests go to YouTube’s image host, and, when enabled, Cloudflare Turnstile processes verification data including your IP address.","The app hashes your IP to count requests and daily downloads. Preview tickets expire after five minutes. Successful job records and media expire 30 minutes after completion. Queue and quota records may remain for up to 24 hours. Your hosting provider and reverse proxy may maintain separate network logs.","Anyone who has your download link can use it until expiry. Contact the operator with privacy questions."],
  copyright:["Copyright takedown","If your work is being downloaded without permission, contact the operator with the YouTube URL, a description of the work, how you represent the rights holder.","Identify the material you want blocked and explain why its use is unauthorized. For public reports, omit private contact details. The operator can block the video and revoke access to existing links."],
  contact:["Contact","For download issues, include the video URL, the format you selected and the error shown. Keep account credentials, cookies and private download links out of your message."]
};
const [title,...paragraphs] = pages[location.pathname.slice(1)];
document.title = title+" · Framekeep";
document.getElementById("heading").textContent = title;
const article = document.getElementById("copy");
for (const text of paragraphs) { const p = document.createElement("p"); p.textContent = text; article.append(p); }
fetch("/api/config").then(r=>r.json()).then(({contact})=>{
  const a = document.createElement("a"); a.href = contact ? "mailto:"+contact : "https://github.com/Shivayt007/YouTube-downloader-/issues/new";
  a.textContent = contact || "Open a public support or takedown request on GitHub"; article.append(a);
}).catch(()=>article.append("Contact information is temporarily unavailable."));
