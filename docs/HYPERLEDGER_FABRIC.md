# Hyperledger Fabric Chaincode & Gateway Integration

## Architecture
- **Chaincode (`fabric/chaincode/evidencetrace/`)**: Go smart contract using `github.com/hyperledger/fabric-contract-api-go` implementing:
  - `RegisterEvidence(evidenceID, evidenceCode, caseID, sha256Hash, evidenceType, purpose, registeredBy)`
  - `RegisterDerivative(parentEvidenceID, childEvidenceID, parentHash, childHash, operation, userID)`
  - `RecordCustodyTransfer(eventID, evidenceID, senderID, receiverID, location, purpose)`
  - `AcknowledgeCustodyTransfer(eventID, decision)`
  - `RecordAccessAudit(auditID, evidenceID, userID, action, metadata)`
  - `RecordVerification(verificationID, evidenceID, computedHash, registeredHash, result, verifiedBy)`
  - `ReadEvidence(evidenceID)`
- **Gateway Bridge (`fabric/gateway-bridge/`)**: Node.js microservice using `@hyperledger/fabric-gateway` and gRPC to submit positional chaincode arguments to Fabric v2.5+ peers.
- **Network Profile (`fabric/network/docker-compose-fabric.yaml`)**: Orderer and ForensicsOrg1 Peer containers.

## Modes: `fabric` vs `simulation`
EvidenceTrace explicitly distinguishes real Hyperledger Fabric transactions (`mode: "fabric"`) from local development ledger simulations (`mode: "simulation"`):
- **`FABRIC_MODE=simulation`** (default for standalone dev): Records HMAC-SHA256 signed, block-linked transactions in `blockchain_transactions` and surfaces a prominent **Dev Simulation Ledger** badge in the UI and API responses.
- **`FABRIC_MODE=fabric`**: Invokes the Fabric Gateway Bridge (`FABRIC_GATEWAY_URL`) with positional chaincode arguments and fails closed with `502 Bad Gateway` if the Fabric peer network is unreachable—never silently faking a real blockchain transaction.
