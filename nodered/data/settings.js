const { readFileSync } = require("node:fs");

const config = JSON.parse(readFileSync("/config/greenhouse.json", "utf8"));

module.exports = {
  flowFile: "flows.json",
  flowFilePretty: true,
  credentialSecret: false,
  functionGlobalContext: { config },
  logging: { console: { level: "info", metrics: false, audit: false } },
};
