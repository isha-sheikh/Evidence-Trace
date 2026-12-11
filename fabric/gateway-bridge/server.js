/**
 * EvidenceTrace Hyperledger Fabric Gateway Bridge
 * Connects the FastAPI backend (FABRIC_MODE=fabric) to a live Hyperledger Fabric v2.5+ network.
 */
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const express = require("express");
const grpc = require("@grpc/grpc-js");
const { connect, signers } = require("@hyperledger/fabric-gateway");

const PORT = process.env.GATEWAY_PORT || 8090;
const GATEWAY_API_KEY = process.env.FABRIC_GATEWAY_API_KEY || "";
const PEER_ENDPOINT = process.env.FABRIC_PEER_ENDPOINT || "localhost:7051";
const TLS_CERT_PATH = process.env.FABRIC_TLS_CERT_PATH || "";
const CERT_PATH = process.env.FABRIC_CERT_PATH || "";
const KEY_PATH = process.env.FABRIC_KEY_PATH || "";
const MSP_ID = process.env.FABRIC_MSP_ID || "ForensicsOrg1MSP";

const app = express();
app.use(express.json({ limit: "1mb" }));

let gatewayInstance = null;

async function getGateway() {
  if (gatewayInstance) return gatewayInstance;
  if (!TLS_CERT_PATH || !CERT_PATH || !KEY_PATH) {
    throw new Error("Fabric MSP credentials (FABRIC_TLS_CERT_PATH, FABRIC_CERT_PATH, FABRIC_KEY_PATH) are not configured.");
  }
  const tlsRootCert = fs.readFileSync(TLS_CERT_PATH);
  const client = new grpc.Client(PEER_ENDPOINT, grpc.credentials.createSsl(tlsRootCert));
  const credentials = fs.readFileSync(CERT_PATH);
  const privateKeyPem = fs.readFileSync(KEY_PATH);
  const privateKey = crypto.createPrivateKey(privateKeyPem);

  gatewayInstance = connect({
    client,
    identity: { mspId: MSP_ID, credentials },
    signer: signers.newPrivateKeySigner(privateKey),
  });
  return gatewayInstance;
}

app.get("/health", (_req, res) => {
  res.json({ status: "ok", mspId: MSP_ID, peerEndpoint: PEER_ENDPOINT });
});

app.post("/api/fabric/invoke", async (req, res) => {
  if (GATEWAY_API_KEY && req.header("X-Gateway-Key") !== GATEWAY_API_KEY) {
    return res.status(401).json({ error: "Unauthorized gateway key" });
  }
  const { channel, chaincode, function: fnName, arguments: positionalArgs, args } = req.body || {};
  if (!channel || !chaincode || !fnName) {
    return res.status(400).json({ error: "channel, chaincode, and function are required" });
  }
  try {
    const gateway = await getGateway();
    const network = gateway.getNetwork(channel);
    const contract = network.getContract(chaincode);
    const serializedArgs = Array.isArray(positionalArgs)
      ? positionalArgs.map((item) => (typeof item === "string" ? item : JSON.stringify(item)))
      : [JSON.stringify(args || {})];
    const commit = await contract.submitAsync(fnName, { arguments: serializedArgs });
    const status = await commit.getStatus();
    if (!status.successful) {
      return res.status(500).json({ error: `Commit failed with code ${status.code}` });
    }
    res.json({
      txId: commit.getTransactionId(),
      blockNumber: Number(status.blockNumber || 0),
    });
  } catch (err) {
    res.status(502).json({ error: err.message });
  }
});

app.post("/api/fabric/evaluate", async (req, res) => {
  if (GATEWAY_API_KEY && req.header("X-Gateway-Key") !== GATEWAY_API_KEY) {
    return res.status(401).json({ error: "Unauthorized gateway key" });
  }
  const { channel, chaincode, function: fnName, arguments: positionalArgs } = req.body || {};
  if (!channel || !chaincode || !fnName) {
    return res.status(400).json({ error: "channel, chaincode, and function are required" });
  }
  try {
    const gateway = await getGateway();
    const network = gateway.getNetwork(channel);
    const contract = network.getContract(chaincode);
    const serializedArgs = Array.isArray(positionalArgs) ? positionalArgs.map(String) : [];
    const resultBytes = await contract.evaluateTransaction(fnName, ...serializedArgs);
    const text = Buffer.from(resultBytes).toString("utf8");
    try {
      res.json({ result: JSON.parse(text) });
    } catch {
      res.json({ result: text });
    }
  } catch (err) {
    res.status(502).json({ error: err.message });
  }
});

app.listen(PORT, () => {
  console.log(`EvidenceTrace Fabric Gateway listening on port ${PORT}`);
});
