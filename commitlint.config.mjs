// Self-contained on purpose: `extends` would need an npm install in a Python repo.
export default {
  parserPreset: {
    parserOpts: {
      headerPattern: /^(\w*)(?:\(([^)]*)\))?!?: (.*)$/,
      headerCorrespondence: ["type", "scope", "subject"],
    },
  },
  rules: {
    // `merge` is only for the merge commit landing a PR into main.
    "type-enum": [2, "always", ["feat", "fix", "refactor", "docs", "test", "chore", "ci", "merge"]],
    "type-empty": [2, "never"],
    "type-case": [2, "always", "lower-case"],
    "scope-case": [2, "always", "kebab-case"],
    "subject-empty": [2, "never"],
    "subject-full-stop": [2, "never", "."],
    "header-max-length": [2, "always", 100],
    "body-leading-blank": [2, "always"],
  },
};
