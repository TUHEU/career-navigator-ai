"""Extend services/career/data/career.json with a larger curated skill graph, roles and sample postings.

IMPORTANT: this is a curated taxonomy written by hand (skill names, rough learning weeks, which skills
help each other), NOT scraped from real job boards. Job postings are synthetic examples.
For real data use scripts/ingest_esco.py and scripts/ingest_postings_csv.py.
Idempotent: running it twice gives the same file.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "common"))
from core.text import normalize  # noqa: E402

PATH = Path(__file__).resolve().parent.parent / "services/career/data/career.json"

# id: (name, weeks, prereqs, related, aliases)
SKILLS = {
 "typescript": ("TypeScript", 3, ["javascript"], ["nodejs", "react", "nestjs", "nextjs"], ["typescript", "ts"]),
 "nestjs": ("NestJS", 3, ["typescript", "nodejs"], ["rest_api", "postgresql", "typescript"], ["nestjs", "nest js"]),
 "nextjs": ("Next.js", 3, ["react"], ["typescript", "react", "rest_api"], ["nextjs", "next js", "next.js"]),
 "postgresql": ("PostgreSQL", 2, ["sql"], ["sql", "mysql", "django"], ["postgresql", "postgres"]),
 "mongodb": ("MongoDB", 2, [], ["nodejs", "nestjs", "sql"], ["mongodb", "mongo"]),
 "redis": ("Redis", 1, [], ["nodejs", "python", "microservices"], ["redis"]),
 "graphql": ("GraphQL", 2, ["rest_api"], ["nodejs", "typescript", "react"], ["graphql"]),
 "fastapi": ("FastAPI", 2, ["python", "rest_api"], ["flask", "python", "docker"], ["fastapi", "fast api"]),
 "django": ("Django", 4, ["python"], ["postgresql", "rest_api", "flask"], ["django"]),
 "php": ("PHP", 4, [], ["mysql", "html_css", "laravel"], ["php"]),
 "laravel": ("Laravel", 3, ["php"], ["mysql", "rest_api", "php"], ["laravel"]),
 "spring_boot": ("Spring Boot", 5, ["java", "rest_api"], ["java", "postgresql", "microservices"], ["spring boot", "spring", "springboot"]),
 "kotlin": ("Kotlin", 4, ["java"], ["java", "android"], ["kotlin"]),
 "android": ("Android development", 5, ["java"], ["kotlin", "rest_api", "flutter"], ["android"]),
 "react_native": ("React Native", 4, ["react"], ["javascript", "typescript", "flutter", "rest_api"], ["react native", "reactnative"]),
 "csharp": ("C#", 5, [], ["dotnet", "sql"], ["c#", "csharp", "c sharp"]),
 "dotnet": ("ASP.NET Core", 4, ["csharp"], ["sql", "rest_api", "csharp"], ["asp.net", "dotnet", ".net", "aspnet"]),
 "golang": ("Go (Golang)", 4, [], ["docker", "microservices", "rest_api"], ["golang", "go lang", "go programming"]),
 "bash_scripting": ("Bash scripting", 2, ["linux"], ["linux", "ci_cd", "ansible"], ["bash", "shell scripting", "shell"]),
 "kubernetes": ("Kubernetes", 5, ["docker", "linux"], ["docker", "cloud", "ci_cd", "terraform", "monitoring"], ["kubernetes", "k8s"]),
 "terraform": ("Terraform", 3, ["cloud"], ["cloud", "ansible", "kubernetes"], ["terraform", "infrastructure as code", "iac"]),
 "ansible": ("Ansible", 2, ["linux"], ["bash_scripting", "terraform", "linux"], ["ansible"]),
 "monitoring": ("Monitoring & logging", 2, ["linux"], ["kubernetes", "docker", "cloud", "incident_response"], ["monitoring", "prometheus", "grafana", "logging"]),
 "aws": ("AWS", 5, ["cloud"], ["cloud", "terraform", "docker", "kubernetes"], ["aws", "amazon web services"]),
 "azure": ("Microsoft Azure", 5, ["cloud"], ["cloud", "dotnet", "terraform"], ["azure"]),
 "microservices": ("Microservices", 3, ["rest_api", "docker"], ["docker", "kubernetes", "redis", "system_design"], ["microservices", "microservice", "microservices architecture"]),
 "system_design": ("System design", 4, ["rest_api", "sql"], ["microservices", "cloud", "redis"], ["system design", "software architecture"]),
 "agile_scrum": ("Agile & Scrum", 1, [], ["git", "project_management", "testing"], ["agile", "scrum", "kanban"]),
 "project_management": ("Project management", 3, [], ["agile_scrum", "communication"], ["project management", "gestion de projet"]),
 "communication": ("Professional communication", 2, [], ["project_management", "agile_scrum"], ["communication", "teamwork", "presentation"]),
 "excel": ("Excel", 2, [], ["power_bi", "statistics", "sql"], ["excel", "spreadsheets"]),
 "power_bi": ("Power BI", 3, ["excel"], ["sql", "data_visualization", "excel"], ["power bi", "powerbi", "tableau"]),
 "data_visualization": ("Data visualisation", 2, ["numpy_pandas"], ["power_bi", "statistics", "python"], ["data visualization", "data visualisation", "matplotlib", "dashboards"]),
 "data_engineering": ("Data pipelines (ETL)", 5, ["sql", "python"], ["postgresql", "docker", "cloud", "numpy_pandas"], ["etl", "data pipelines", "data engineering", "airflow"]),
 "nlp": ("Natural language processing", 5, ["machine_learning"], ["deep_learning", "python", "llm_apps"], ["nlp", "natural language processing", "text mining"]),
 "computer_vision": ("Computer vision", 5, ["deep_learning"], ["python", "machine_learning"], ["computer vision", "opencv", "image processing"]),
 "llm_apps": ("LLM applications", 4, ["python", "rest_api"], ["nlp", "fastapi", "docker", "redis"], ["llm", "llms", "prompt engineering", "rag", "langchain", "generative ai"]),
 "mlops": ("MLOps", 4, ["machine_learning", "docker"], ["ci_cd", "cloud", "monitoring"], ["mlops", "model deployment"]),
 "ui_ux": ("UI/UX design", 4, [], ["figma", "html_css", "flutter"], ["ui", "ux", "ui/ux", "user experience", "design thinking"]),
 "figma": ("Figma", 1, [], ["ui_ux", "html_css"], ["figma"]),
 "odoo": ("Odoo development", 6, ["python", "postgresql"], ["python", "erp_concepts", "rest_api"], ["odoo"]),
 "erp_concepts": ("ERP concepts", 2, [], ["odoo", "sql", "project_management"], ["erp", "enterprise resource planning"]),
 "siem_soc": ("SOC & SIEM", 4, ["networking", "cybersecurity_basics"], ["incident_response", "linux", "monitoring"], ["soc", "siem", "splunk", "security monitoring"]),
 "incident_response": ("Incident response", 3, ["cybersecurity_basics"], ["siem_soc", "linux", "monitoring"], ["incident response", "forensics"]),
 "cryptography": ("Applied cryptography", 3, ["cybersecurity_basics"], ["networking", "python"], ["cryptography", "encryption", "tls"]),
}
# id: (name, required, aliases)
ROLES = {
 "data_analyst": ("Data analyst", ["sql", "excel", "python", "numpy_pandas", "data_visualization", "statistics"], ["data analyst", "analyste de donnees", "bi analyst"]),
 "data_engineer": ("Data engineer", ["python", "sql", "data_engineering", "postgresql", "docker", "git"], ["data engineer", "ingenieur donnees"]),
 "qa_engineer": ("QA engineer", ["testing", "git", "python", "agile_scrum", "rest_api"], ["qa engineer", "test engineer", "tester"]),
 "cloud_engineer": ("Cloud engineer", ["cloud", "aws", "linux", "terraform", "docker", "networking"], ["cloud engineer", "ingenieur cloud"]),
 "sre_engineer": ("Site reliability engineer", ["linux", "kubernetes", "monitoring", "bash_scripting", "ci_cd", "cloud"], ["sre", "site reliability engineer"]),
 "erp_developer": ("ERP / Odoo developer", ["python", "postgresql", "odoo", "erp_concepts", "git", "rest_api"], ["odoo developer", "erp developer", "developpeur odoo"]),
 "ui_ux_designer": ("UI/UX designer", ["ui_ux", "figma", "html_css", "communication"], ["ui designer", "ux designer", "product designer"]),
 "soc_analyst": ("SOC analyst", ["siem_soc", "networking", "linux", "incident_response", "cybersecurity_basics"], ["soc analyst", "security operations", "analyste soc"]),
 "llm_engineer": ("AI / LLM engineer", ["python", "llm_apps", "nlp", "fastapi", "docker", "git"], ["llm engineer", "ai engineer", "ingenieur ia", "genai engineer"]),
 "java_backend_developer": ("Java backend developer", ["java", "spring_boot", "sql", "rest_api", "git", "microservices"], ["java developer", "spring developer", "java backend"]),
 "nodejs_backend_developer": ("Node.js / NestJS backend developer", ["nodejs", "typescript", "nestjs", "postgresql", "rest_api", "git"], ["nestjs developer", "node backend", "node.js developer"]),
 "android_developer": ("Android developer", ["android", "kotlin", "java", "rest_api", "git"], ["android developer", "developpeur android"]),
 "project_manager": ("IT project manager", ["project_management", "agile_scrum", "communication", "excel"], ["project manager", "chef de projet", "scrum master"]),
 "data_scientist": ("Data scientist", ["python", "statistics", "numpy_pandas", "machine_learning", "data_visualization", "sql"], ["data scientist", "data science", "scientifique des donnees"]),
 "frontend_developer": ("Frontend developer", ["html_css", "javascript", "react", "git", "testing"], ["frontend developer", "front end developer", "react developer", "developpeur front end"]),
}
# aliases that were ambiguous or wrong in the base file (an alias must point at exactly one skill / role)
REMOVE_SKILL_ALIASES = {
    "cloud": ["aws", "azure"],          # aws / azure are skills of their own
    "rest_api": ["rest"],               # "the rest of ..." is not a skill
    "power_bi": ["tableau"],            # Tableau is a different tool, listed under data_visualization
}
REMOVE_ROLE_ALIASES = {
    "devops_engineer": ["sre", "site reliability engineer"],       # belong to sre_engineer
    "ml_engineer": ["ai engineer", "data scientist"],             # llm_engineer / data_scientist
    "fullstack_web_developer": ["frontend developer"],            # frontend_developer
}
# extra aliases (English, French, common tools) merged into the skills above and the base file
ALIASES = {
 "python": ["python3", "python 3"],
 "sql": ["sql server", "mssql", "t sql", "requetes sql", "sqlite", "relational database", "bases de donnees relationnelles"],
 "git": ["gitlab", "bitbucket", "version control", "gestion de versions"],
 "html_css": ["html5", "css3", "sass", "tailwind", "bootstrap"],
 "javascript": ["ecmascript", "es6", "vanilla js", "java script"],
 "react": ["react js"],
 "nodejs": ["expressjs", "express js"],
 "rest_api": ["restful", "restful api", "restful apis", "rest services", "rest endpoints", "web services", "api rest"],
 "linux": ["debian", "centos", "unix", "red hat"],
 "networking": ["reseau", "reseaux", "tcp ip", "routing", "ccna", "vlan"],
 "docker": ["docker compose", "containerization", "conteneurs", "dockerfile"],
 "ci_cd": ["github actions", "gitlab ci", "jenkins", "continuous integration", "continuous delivery", "circleci", "integration continue"],
 "cloud": ["cloud computing", "cloud services", "gcp", "google cloud"],
 "statistics": ["statistical analysis", "statistiques", "hypothesis testing"],
 "numpy_pandas": ["scipy", "dataframes"],
 "machine_learning": ["scikit learn", "sklearn", "apprentissage automatique", "xgboost", "random forest"],
 "deep_learning": ["tensorflow", "pytorch", "keras", "apprentissage profond", "cnn", "lstm"],
 "cybersecurity_basics": ["securite informatique", "cybersecurite", "owasp", "information security", "network security"],
 "pentesting": ["penetration testing", "pentest", "kali linux", "metasploit", "burp suite", "test d intrusion"],
 "testing": ["pytest", "jest", "junit", "selenium", "cypress", "test automation", "tests unitaires", "tdd"],
 "java": ["j2ee", "jakarta ee"],
 "postgresql": ["psql"],
 "mongodb": ["nosql"],
 "android": ["android studio", "android sdk"],
 "golang": ["go language"],
 "bash_scripting": ["shell script", "shell scripts"],
 "kubernetes": ["helm", "kubectl", "openshift"],
 "monitoring": ["elk", "datadog", "observability", "supervision"],
 "aws": ["ec2", "amazon s3"],
 "microservices": ["micro services"],
 "system_design": ["design patterns", "architecture logicielle", "scalability"],
 "agile_scrum": ["jira", "methodes agiles", "agile methodologies", "agile methodology"],
 "project_management": ["gestion de projets", "pmp", "prince2", "project planning"],
 "communication": ["communication skills", "soft skills", "travail en equipe", "public speaking"],
 "excel": ["microsoft excel", "ms excel", "pivot tables", "tableaux croises dynamiques", "vba"],
 "power_bi": ["dax"],
 "data_visualization": ["tableau", "seaborn", "plotly", "looker", "visualisation de donnees", "data viz"],
 "data_engineering": ["spark", "pyspark", "kafka", "data warehouse", "hadoop", "dbt", "pipelines de donnees"],
 "nlp": ["traitement du langage naturel", "spacy", "nltk", "hugging face"],
 "computer_vision": ["vision par ordinateur", "yolo"],
 "llm_apps": ["large language model", "large language models", "openai api", "chatbot", "chatbots"],
 "mlops": ["mlflow", "kubeflow", "model deployment", "model serving"],
 "ui_ux": ["wireframes", "wireframing", "prototyping", "user interface design", "maquettage"],
 "figma": ["adobe xd"],
 "erp_concepts": ["sap", "dolibarr"],
 "siem_soc": ["qradar", "wazuh", "security operations center"],
 "incident_response": ["incident handling", "digital forensics", "reponse aux incidents"],
 "cryptography": ["pki", "ssl", "cryptographie", "chiffrement"],
}
# (title, city, required, nice, min_years, education)
JOBS = [
 ("Data Analyst", "Yaounde", ["sql", "excel", "data_visualization"], ["python", "power_bi"], 0, "bachelor"),
 ("BI Developer", "Douala", ["sql", "power_bi", "excel"], ["python", "data_visualization"], 1, "bachelor"),
 ("Data Engineer", "Remote", ["python", "sql", "data_engineering", "docker"], ["postgresql", "cloud", "git"], 2, "bachelor"),
 ("Junior QA Engineer", "Yaounde", ["testing", "agile_scrum"], ["python", "git", "rest_api"], 0, "any"),
 ("Automation Test Engineer", "Remote", ["testing", "python", "ci_cd", "rest_api"], ["docker", "git"], 2, "bachelor"),
 ("Cloud Engineer", "Remote", ["cloud", "aws", "linux", "terraform"], ["docker", "kubernetes", "networking"], 2, "bachelor"),
 ("Site Reliability Engineer", "Remote", ["linux", "kubernetes", "monitoring", "ci_cd"], ["terraform", "bash_scripting", "cloud"], 3, "bachelor"),
 ("Odoo Developer", "Yaounde", ["python", "odoo", "postgresql", "erp_concepts"], ["git", "rest_api"], 1, "bachelor"),
 ("Junior Odoo Developer", "Douala", ["python", "odoo"], ["postgresql", "erp_concepts", "git"], 0, "any"),
 ("ERP Functional Consultant", "Douala", ["erp_concepts", "project_management", "communication"], ["odoo", "sql", "excel"], 1, "bachelor"),
 ("UI/UX Designer", "Yaounde", ["ui_ux", "figma", "communication"], ["html_css"], 0, "any"),
 ("Product Designer", "Remote", ["ui_ux", "figma", "html_css", "communication"], ["agile_scrum"], 2, "bachelor"),
 ("SOC Analyst (Tier 1)", "Douala", ["siem_soc", "networking", "cybersecurity_basics"], ["linux", "incident_response"], 0, "bachelor"),
 ("Incident Responder", "Remote", ["incident_response", "linux", "siem_soc", "networking"], ["python", "cryptography"], 3, "bachelor"),
 ("AI / LLM Engineer", "Remote", ["python", "llm_apps", "fastapi", "rest_api"], ["nlp", "docker", "redis", "mlops"], 1, "bachelor"),
 ("NLP Engineer", "Remote", ["python", "nlp", "machine_learning", "deep_learning"], ["llm_apps", "docker"], 2, "master"),
 ("Computer Vision Engineer", "Remote", ["python", "computer_vision", "deep_learning"], ["docker", "mlops"], 2, "master"),
 ("MLOps Engineer", "Remote", ["mlops", "docker", "python", "ci_cd"], ["kubernetes", "cloud", "monitoring"], 2, "bachelor"),
 ("Java Backend Developer", "Douala", ["java", "spring_boot", "sql", "rest_api"], ["microservices", "docker", "git"], 1, "bachelor"),
 ("Android Developer", "Yaounde", ["android", "kotlin", "rest_api"], ["java", "git", "testing"], 1, "any"),
 ("React Native Developer", "Remote", ["react_native", "javascript", "rest_api"], ["typescript", "git", "testing"], 1, "any"),
 ("NestJS Backend Developer", "Remote", ["nodejs", "typescript", "nestjs", "rest_api"], ["postgresql", "docker", "git"], 1, "bachelor"),
 ("Next.js Frontend Developer", "Remote", ["react", "nextjs", "typescript", "html_css"], ["rest_api", "testing", "git"], 1, "any"),
 ("PHP / Laravel Developer", "Yaounde", ["php", "laravel", "mysql"], ["html_css", "git", "rest_api"], 0, "any"),
 ("Django Developer", "Remote", ["python", "django", "postgresql", "rest_api"], ["docker", "git", "testing"], 1, "bachelor"),
 (".NET Developer", "Douala", ["csharp", "dotnet", "sql"], ["azure", "rest_api", "git"], 1, "bachelor"),
 ("Go Backend Developer", "Remote", ["golang", "rest_api", "microservices"], ["docker", "kubernetes", "postgresql"], 2, "bachelor"),
 ("Solutions Architect", "Remote", ["system_design", "microservices", "cloud", "communication"], ["kubernetes", "aws", "sql"], 5, "bachelor"),
 ("IT Project Manager", "Yaounde", ["project_management", "agile_scrum", "communication"], ["excel", "erp_concepts"], 2, "bachelor"),
 ("Scrum Master", "Remote", ["agile_scrum", "communication", "project_management"], ["git"], 2, "any"),
 ("Data Scientist", "Remote", ["python", "statistics", "numpy_pandas", "machine_learning"], ["sql", "data_visualization", "deep_learning"], 2, "bachelor"),
 ("Junior Data Scientist", "Douala", ["python", "statistics", "numpy_pandas"], ["machine_learning", "sql"], 0, "bachelor"),
 ("Frontend Developer", "Douala", ["html_css", "javascript", "react"], ["typescript", "git", "testing"], 1, "any"),
 ("Junior Web Developer", "Yaounde", ["html_css", "javascript", "git"], ["react", "rest_api"], 0, "any"),
 ("Network Administrator", "Douala", ["networking", "linux", "cybersecurity_basics"], ["bash_scripting", "monitoring"], 1, "any"),
 ("Technical Support Engineer", "Yaounde", ["linux", "networking", "communication"], ["sql", "bash_scripting"], 0, "any"),
 ("Data Visualization Analyst", "Remote", ["data_visualization", "excel", "sql"], ["power_bi", "python"], 1, "bachelor"),
 ("Cybersecurity Consultant", "Remote", ["cybersecurity_basics", "pentesting", "networking", "communication"], ["cryptography", "python"], 2, "bachelor"),
]


def merge_aliases(current, extra, remove=()):
    out = [a for a in current if a not in remove]
    for a in extra:
        if a not in out:
            out.append(a)
    return out


def main():
    data = json.loads(PATH.read_text(encoding="utf-8"))
    for sid, (name, weeks, pre, rel, al) in SKILLS.items():
        data["skills"][sid] = {"name": name, "weeks": weeks, "prereqs": pre, "related": rel, "aliases": al}
    for rid, (name, req, al) in ROLES.items():
        data["roles"][rid] = {"name": name, "required": req, "aliases": al}
    for rid, drop in REMOVE_ROLE_ALIASES.items():
        data["roles"][rid]["aliases"] = merge_aliases(data["roles"][rid]["aliases"], [], drop)
    for sid, s in data["skills"].items():
        s["aliases"] = merge_aliases(s["aliases"], ALIASES.get(sid, []), REMOVE_SKILL_ALIASES.get(sid, ()))
    keep = [j for j in data["jobs"] if not j["id"].startswith("x")]
    data["jobs"] = keep + [
        {"id": f"x{i + 1}", "title": t, "city": c, "required": r, "nice": n, "min_years": y, "education": e}
        for i, (t, c, r, n, y, e) in enumerate(JOBS)]
    data["_note"] = ("Curated skill graph and SYNTHETIC sample postings (hand-written, not scraped). "
                     "Replace/extend with real data via scripts/ingest_esco.py and scripts/ingest_postings_csv.py.")
    # validate every reference
    ids = set(data["skills"])
    errs = []
    for sid, s in data["skills"].items():
        for k in ("prereqs", "related"):
            errs += [f"skill {sid}.{k}: {x}" for x in s[k] if x not in ids]
    for rid, r in data["roles"].items():
        errs += [f"role {rid}: {x}" for x in r["required"] if x not in ids]
    for j in data["jobs"]:
        errs += [f"job {j['id']}: {x}" for x in j["required"] + j["nice"] if x not in ids]
    # an alias must identify exactly one skill and one role (the first owner would silently win otherwise)
    for kind, table in (("skill", data["skills"]), ("role", data["roles"])):
        owner = {}
        for ident, item in table.items():
            for a in [item["name"], *item["aliases"]]:
                n = normalize(a)
                if n in owner and owner[n] != ident:
                    errs.append(f"{kind} alias '{a}' used by both {owner[n]} and {ident}")
                owner.setdefault(n, ident)
    # prerequisite graph must be acyclic
    state = {}

    def dfs(n):
        if state.get(n) == 1:
            errs.append(f"cycle at {n}")
            return
        if state.get(n) == 2:
            return
        state[n] = 1
        for p in data["skills"][n]["prereqs"]:
            dfs(p)
        state[n] = 2
    for n in ids:
        dfs(n)
    if errs:
        sys.exit("INVALID: " + "; ".join(errs))
    PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"skills={len(data['skills'])} roles={len(data['roles'])} jobs={len(data['jobs'])}")


main()
