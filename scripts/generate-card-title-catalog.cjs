const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

const root = path.resolve(__dirname, '..');
const dataRoot = path.join(root, 'src', 'data');
const outputPath = path.join(dataRoot, 'cardTitleCatalog.ts');
const cardDirectories = fs.readdirSync(dataRoot, { withFileTypes: true })
  .filter(entry => entry.isDirectory() && /Cards$/i.test(entry.name))
  .map(entry => path.join(dataRoot, entry.name));
const cardTitles = new Set();
const supportingTitles = new Set();
const roleTransformedTitles = new Set();
const cardsWithoutMetric = new Set();

function sourceFiles(directory) {
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const fullPath = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(fullPath);
    return entry.isFile() && /\.tsx?$/.test(entry.name) && !/\.d\.ts$/.test(entry.name) ? [fullPath] : [];
  });
}

function propertyName(property) {
  if (!property.name) return null;
  if (ts.isIdentifier(property.name) || ts.isStringLiteralLike(property.name)) return property.name.text;
  return null;
}

for (const filePath of cardDirectories.flatMap(sourceFiles)) {
  const text = fs.readFileSync(filePath, 'utf8');
  const source = ts.createSourceFile(filePath, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
  const visit = node => {
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.name.text === 'ROLE_TRANSFORMED_CARD_TITLES') {
      const collectRoleTitles = value => {
        if (ts.isStringLiteralLike(value)) {
          const title = value.text.trim();
          if (title) roleTransformedTitles.add(title);
          return;
        }
        ts.forEachChild(value, collectRoleTitles);
      };
      if (node.initializer) collectRoleTitles(node.initializer);
    }
    if (ts.isObjectLiteralExpression(node)) {
      const properties = new Map(node.properties.map(property => [propertyName(property), property]));
      const titleProperty = properties.get('title');
      if (properties.has('id') && properties.has('icon') && titleProperty) {
        const initializer = titleProperty.initializer;
        if (!initializer || !ts.isStringLiteralLike(initializer)) {
          throw new Error(`Card title must be a string literal in ${path.relative(root, filePath)}:${source.getLineAndCharacterOfPosition(titleProperty.getStart()).line + 1}`);
        }
        const title = initializer.text.trim();
        if (title) {
          cardTitles.add(title);
          if (!properties.has('metric')) cardsWithoutMetric.add(title);
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
}

// These API-seeded supporting cards are rendered outside the ProjectCardSet arrays.
const apiSurfacePath = path.join(root, 'src', 'components', 'ui', 'ApiSeedSurface.tsx');
const apiSurfaceText = fs.readFileSync(apiSurfacePath, 'utf8');
const apiSurface = ts.createSourceFile(apiSurfacePath, apiSurfaceText, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
const collectSupportingTitles = node => {
  if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.name.text === 'SUPPORTING_CARD_TITLES_BY_VIEW') {
    const collectStrings = value => {
      if (ts.isStringLiteralLike(value)) {
        supportingTitles.add(value.text.trim());
        return;
      }
      ts.forEachChild(value, collectStrings);
    };
    if (node.initializer) collectStrings(node.initializer);
    return;
  }
  ts.forEachChild(node, collectSupportingTitles);
};
collectSupportingTitles(apiSurface);

const orderedTitles = [...new Set([...cardTitles, ...supportingTitles, ...roleTransformedTitles])].sort((left, right) => left.localeCompare(right));
if (orderedTitles.length === 0) throw new Error('No card titles were discovered.');

const metricsPath = path.join(root, 'backend', 'app', 'project_card_metrics.py');
const metricsSource = fs.readFileSync(metricsPath, 'utf8');
const normalizeTitle = value => value.trim().toLowerCase().replace(/\s+/g, ' ');
function pythonDictKeys(marker) {
  const markerOffset = metricsSource.indexOf(marker);
  if (markerOffset < 0) throw new Error(`Backend card contract declaration not found: ${marker}`);
  const openOffset = metricsSource.indexOf('{', markerOffset);
  const closeOffset = metricsSource.indexOf('\n}', openOffset);
  if (openOffset < 0 || closeOffset < 0) throw new Error(`Backend card contract declaration is malformed: ${marker}`);
  const block = metricsSource.slice(openOffset, closeOffset);
  return new Set([...block.matchAll(/^\s+"([^"]+)":/gm)].map(match => normalizeTitle(match[1])));
}

const metricTitles = pythonDictKeys('CARD_METRIC_RULES: dict[str, tuple[str, str, str, str]] = {');
const requirementTitles = pythonDictKeys('CARD_DATA_REQUIREMENTS: dict[str, str] = {');
const uncoveredTitles = orderedTitles.filter(title => !metricTitles.has(normalizeTitle(title)) && !requirementTitles.has(normalizeTitle(title)));
if (uncoveredTitles.length > 0) {
  throw new Error(`Cards need an exact API metric rule or a specific N/A data requirement: ${uncoveredTitles.join(', ')}`);
}
const mappedTitleCount = orderedTitles.filter(title => metricTitles.has(normalizeTitle(title))).length;
const requirementOnlyTitleCount = orderedTitles.length - mappedTitleCount;

const output = [
  '// Generated by scripts/generate-card-title-catalog.cjs; do not edit by hand.',
  `export const PRODUCT_CARD_TITLES = ${JSON.stringify(orderedTitles, null, 2)} as const;`,
  '',
].join('\n');

if (process.argv.includes('--check')) {
  const current = fs.existsSync(outputPath) ? fs.readFileSync(outputPath, 'utf8').replace(/\r\n/g, '\n') : '';
  if (current !== output) {
    console.error(`Card title catalog is stale. Run: npm run generate:card-title-catalog (${orderedTitles.length} titles discovered).`);
    process.exitCode = 1;
  } else {
    console.log(`Card title catalog is current (${cardTitles.size} card-module titles, ${supportingTitles.size} API support titles, ${roleTransformedTitles.size} role-transformed titles, ${orderedTitles.length} unique; ${mappedTitleCount} metric-backed and ${requirementOnlyTitleCount} explicitly unavailable until required source data exists; ${cardsWithoutMetric.size} card titles have no static metric field).`);
  }
} else {
  fs.writeFileSync(outputPath, output, 'utf8');
  console.log(`Generated ${path.relative(root, outputPath)} with ${cardTitles.size} card-module titles, ${supportingTitles.size} API support titles, ${roleTransformedTitles.size} role-transformed titles, and ${orderedTitles.length} unique titles (${mappedTitleCount} metric-backed, ${requirementOnlyTitleCount} explicitly unavailable until required source data exists, ${cardsWithoutMetric.size} card titles have no static metric field).`);
}
