const http = require("http");
const os = require("os");

const port = process.env.PORT || 3000;

http.createServer((req, res) => {
  if (req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify({ status: "ok" }));
  }
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end(`<h1>Hello from DeployEase (Node.js)</h1><p>Served by ${os.hostname()}</p>`);
}).listen(port, "127.0.0.1", () => console.log(`listening on ${port}`));
