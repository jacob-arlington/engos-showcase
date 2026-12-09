const fs = require('fs');
const path = require('path');

const files = {
  'src/views/DashboardView.tsx': [
    ['style={{ fontSize: "1.625rem" }}>86</div>', 'style={{ fontSize: "1.3rem" }}>86</div>'],
    ['style={{ fontSize: "1.625rem", color: "var(--red)" }}>2</div>', 'style={{ fontSize: "1.3rem", color: "var(--red)" }}>2</div>'],
    ['style={{ fontSize: "1.625rem" }}>5</div>', 'style={{ fontSize: "1.3rem" }}>5</div>'],
    ['style={{ fontSize: "1.625rem" }}>3</div>\n            <div className="metric-fade">/ 4 passing</div>', 'style={{ fontSize: "1.3rem" }}>3</div>\n            <div className="metric-fade">/ 4 passing</div>'],
    ['style={{ fontSize: "1.625rem" }}>1</div>', 'style={{ fontSize: "1.3rem" }}>1</div>'],
    ['style={{ fontSize: "1.625rem" }}>15</div>', 'style={{ fontSize: "1.3rem" }}>15</div>'],
    ['style={{ fontSize: "1.625rem" }}>4.8</div>', 'style={{ fontSize: "1.3rem" }}>4.8</div>'],
    ['style={{ fontSize: "1.625rem" }}>94</div>', 'style={{ fontSize: "1.3rem" }}>94</div>'],
    ['style={{ fontSize: "1.625rem" }}>12</div>', 'style={{ fontSize: "1.3rem" }}>12</div>'],
    ['style={{ fontSize: "1.625rem" }}>2</div>\n            <div className="metric-fade">open</div>', 'style={{ fontSize: "1.3rem" }}>2</div>\n            <div className="metric-fade">open</div>'],
    ['style={{ fontSize: "1.625rem" }}>3</div>\n            <div className="metric-fade">pending</div>', 'style={{ fontSize: "1.3rem" }}>3</div>\n            <div className="metric-fade">pending</div>'],
    ['style={{ fontSize: "1.75rem" }}>4.2</div>', 'style={{ fontSize: "1.4rem" }}>4.2</div>'],
    ['style={{ fontSize: "1.75rem", color: "var(--green)" }}>3.4', 'style={{ fontSize: "1.4rem", color: "var(--green)" }}>3.4'],
    ['style={{ fontSize: "1.75rem", color: "var(--amber)" }}>12</div>', 'style={{ fontSize: "1.4rem", color: "var(--amber)" }}>12</div>']
  ],
  'src/views/QualityView.tsx': [
    ['style={{fontSize: "2.5rem", color: "var(--green)"}}>94', 'style={{fontSize: "2rem", color: "var(--green)"}}>94'],
    ['style={{fontSize: "1.75rem"}}>1,240', 'style={{fontSize: "1.4rem"}}>1,240'],
    ['style={{fontSize: "1.75rem", color: "var(--amber)"}}>3', 'style={{fontSize: "1.4rem", color: "var(--amber)"}}>3']
  ],
  'src/views/IntelligenceView.tsx': [
    ['style={{fontSize: "1.625rem", ...(card.metric.color ? {color: card.metric.color} : {})}}', 'style={{fontSize: "1.3rem", ...(card.metric.color ? {color: card.metric.color} : {})}}']
  ],
  'src/views/InsightsView.tsx': [
    ['style={{fontSize: "2.125rem", color: "var(--amber)"}}>14', 'style={{fontSize: "1.7rem", color: "var(--amber)"}}>14'],
    ['style={{fontSize: "2rem"}}>4.2', 'style={{fontSize: "1.6rem"}}>4.2'],
    ['style={{fontSize: "1.75rem"}}>$18.2', 'style={{fontSize: "1.4rem"}}>$18.2'],
    ['style={{fontSize: "2.125rem", color: "var(--green)"}}>3.4', 'style={{fontSize: "1.7rem", color: "var(--green)"}}>3.4'],
    ['style={{fontSize: "2.125rem", color: "var(--amber)"}}>3', 'style={{fontSize: "1.7rem", color: "var(--amber)"}}>3'],
    ['style={{fontSize: "1.75rem"}}>18', 'style={{fontSize: "1.4rem"}}>18'],
    ['style={{fontSize: "1.75rem"}}>24', 'style={{fontSize: "1.4rem"}}>24'],
    ['style={{fontSize: "1.75rem"}}>4', 'style={{fontSize: "1.4rem"}}>4']
  ],
  'src/views/DevelopmentView.tsx': [
    ['style={{fontSize: "1.625rem"}}>3', 'style={{fontSize: "1.3rem"}}>3'],
    ['style={{fontSize: "1.375rem"}}>88', 'style={{fontSize: "1.1rem"}}>88']
  ],
  'src/views/ReleaseView.tsx': [
    ['style={{fontSize: "1.75rem", color: "var(--amber)"}}>2', 'style={{fontSize: "1.4rem", color: "var(--amber)"}}>2']
  ]
};

for (const [relPath, reps] of Object.entries(files)) {
  const fullPath = path.join(process.cwd(), relPath);
  let content = fs.readFileSync(fullPath, 'utf8');
  for (const [from, to] of reps) {
    const count = (content.match(new RegExp(from.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) || []).length;
    if (count !== 1) {
      console.error('ERROR: ' + relPath + ' has ' + count + ' matches for: ' + from);
      process.exit(1);
    }
    content = content.replace(from, to);
  }
  fs.writeFileSync(fullPath, content);
  console.log('Updated ' + relPath);
}
console.log('Done');
