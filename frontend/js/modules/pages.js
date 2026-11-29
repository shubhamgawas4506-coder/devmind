export const groups = [
    {
        name: "Workspace",
        items: [
            ["overview", "Overview", "overview"],
            ["repositories", "Repositories", "folder"],
            ["intelligence", "Intelligence", "activity"],
            ["assistant", "AI Assistant", "chat"], ["ai-studio", "AI Studio", "cpu"]
        ]
    },
    {
        name: "Engineering",
        items: [
            ["review", "Code Review", "code"],
            ["debugger", "Debugger", "bug"],
            ["security", "Security", "shield"],
            ["patches", "Patch Workspace", "patch"],
            ["architecture", "Architecture", "network"]
        ]
    },
    {
        name: "Knowledge",
        items: [
            ["documentation", "Documentation", "book"],
            ["memory", "Engineering Memory", "memory"]
        ]
    },
    {
        name: "Operations",
        items: [
            ["monitoring", "Monitoring", "activity"],
            ["github", "GitHub", "git"],
            ["settings", "Settings", "settings"]
        ]
    }
];

export const pages = groups.flatMap(group => group.items);

export const modules = {
    repositories: {
        description: "Explore and understand your software repositories.",
        phase: 5,
        features: [
            "Git repository imports",
            "Repository file explorer",
            "Language and dependency analysis",
            "Source code indexing"
        ]
    },
    assistant: {
        description: "Work with an AI assistant grounded in repository context.",
        phase: 10,
        features: [
            "Repository-aware conversations",
            "Semantic code retrieval",
            "Source references",
            "Interchangeable AI providers"
        ]
    },
    review: {
        description: "Review software quality with evidence-based findings.",
        phase: 7,
        features: [
            "Deterministic static analysis",
            "AI-assisted code explanations",
            "Severity classification",
            "File and line references"
        ]
    },
    debugger: {
        description: "Investigate failures and identify potential root causes.",
        phase: 8,
        features: [
            "Traceback analysis",
            "Repository context retrieval",
            "Root cause investigation",
            "Suggested fixes"
        ]
    },
    security: {
        description: "Identify insecure patterns and prioritize remediation.",
        phase: 7,
        features: [
            "Secret detection",
            "Static security checks",
            "Finding severity",
            "Remediation guidance"
        ]
    },
    patches: {
        description: "Inspect proposed changes before approving them.",
        phase: 9,
        features: [
            "Side-by-side code diffs",
            "Patch validation",
            "Human approval",
            "Change history"
        ]
    },
    architecture: {
        description: "Understand relationships within your software systems.",
        phase: 11,
        features: [
            "Dependency visualization",
            "Module relationships",
            "Architecture summaries",
            "Source-backed diagrams"
        ]
    },
    documentation: {
        description: "Maintain technical knowledge alongside your code.",
        phase: 11,
        features: [
            "Repository documentation",
            "API documentation",
            "Architecture descriptions",
            "Documentation freshness"
        ]
    },
    memory: {
        description: "Preserve engineering decisions and historical context.",
        phase: 11,
        features: [
            "Architecture decision records",
            "Engineering knowledge retrieval",
            "Decision history",
            "Source references"
        ]
    },
    monitoring: {
        description: "Understand operational health and software reliability.",
        phase: 13,
        features: [
            "Application error tracking",
            "Reliability metrics",
            "Anomaly detection",
            "Operational reports"
        ]
    },
    github: {
        description: "Connect engineering workflows to GitHub.",
        phase: 12,
        features: [
            "Repository connections",
            "Pull request analysis",
            "CI failure investigation",
            "Approval-based publication"
        ]
    }
};
