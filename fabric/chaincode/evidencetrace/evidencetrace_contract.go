package main

import (
	"encoding/json"
	"fmt"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

// EvidenceTraceContract implements Hyperledger Fabric smart contract logic for digital evidence
// provenance, derivative lineage, chain-of-custody, integrity verification, and granular access audits.
// Evidence files remain off-chain in MinIO; only hashes, identifiers, and provenance records live on-chain.
type EvidenceTraceContract struct {
	contractapi.Contract
}

type EvidenceRecord struct {
	RecordType    string `json:"recordType"`
	EvidenceID    string `json:"evidenceId"`
	EvidenceCode  string `json:"evidenceCode"`
	CaseID        string `json:"caseId"`
	SHA256Hash    string `json:"sha256Hash"`
	EvidenceType  string `json:"evidenceType"`
	Purpose       string `json:"purpose"`
	RegisteredBy  string `json:"registeredBy"`
	Timestamp     string `json:"timestamp"`
	TxID          string `json:"txId"`
}

type DerivativeLink struct {
	RecordType       string `json:"recordType"`
	ParentEvidenceID string `json:"parentEvidenceId"`
	ChildEvidenceID  string `json:"childEvidenceId"`
	ParentHash       string `json:"parentHash"`
	ChildHash        string `json:"childHash"`
	Operation        string `json:"operation"`
	UserID           string `json:"userId"`
	Timestamp        string `json:"timestamp"`
	TxID             string `json:"txId"`
}

type CustodyLedgerEvent struct {
	RecordType string `json:"recordType"`
	EventID    string `json:"eventId"`
	EvidenceID string `json:"evidenceId"`
	SenderID   string `json:"senderId"`
	ReceiverID string `json:"receiverId"`
	Location   string `json:"location"`
	Purpose    string `json:"purpose"`
	Status     string `json:"status"`
	Timestamp  string `json:"timestamp"`
	TxID       string `json:"txId"`
}

type AuditLedgerEvent struct {
	RecordType string `json:"recordType"`
	AuditID    string `json:"auditId"`
	EvidenceID string `json:"evidenceId"`
	UserID     string `json:"userId"`
	Action     string `json:"action"`
	Metadata   string `json:"metadata"`
	Timestamp  string `json:"timestamp"`
	TxID       string `json:"txId"`
}

type VerificationLedgerEvent struct {
	RecordType     string `json:"recordType"`
	VerificationID string `json:"verificationId"`
	EvidenceID     string `json:"evidenceId"`
	ComputedHash   string `json:"computedHash"`
	RegisteredHash string `json:"registeredHash"`
	Result         string `json:"result"`
	VerifiedBy     string `json:"verifiedBy"`
	Timestamp      string `json:"timestamp"`
	TxID           string `json:"txId"`
}

func (c *EvidenceTraceContract) getTxTimestamp(ctx contractapi.TransactionContextInterface) (string, error) {
	ts, err := ctx.GetStub().GetTxTimestamp()
	if err != nil {
		return "", err
	}
	return fmt.Sprintf("%d.%09d", ts.Seconds, ts.Nanos), nil
}

func (c *EvidenceTraceContract) RegisterEvidence(
	ctx contractapi.TransactionContextInterface,
	evidenceID, evidenceCode, caseID, sha256Hash, evidenceType, purpose, registeredBy string,
) error {
	key := "EVIDENCE:" + evidenceID
	existing, err := ctx.GetStub().GetState(key)
	if err != nil {
		return err
	}
	if existing != nil {
		return fmt.Errorf("evidence %s already registered on ledger", evidenceID)
	}
	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	rec := EvidenceRecord{
		RecordType:   "EVIDENCE",
		EvidenceID:   evidenceID,
		EvidenceCode: evidenceCode,
		CaseID:       caseID,
		SHA256Hash:   sha256Hash,
		EvidenceType: evidenceType,
		Purpose:      purpose,
		RegisteredBy: registeredBy,
		Timestamp:    ts,
		TxID:         ctx.GetStub().GetTxID(),
	}
	raw, err := json.Marshal(rec)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState(key, raw)
}

func (c *EvidenceTraceContract) RegisterDerivative(
	ctx contractapi.TransactionContextInterface,
	parentEvidenceID, childEvidenceID, parentHash, childHash, operation, userID string,
) error {
	parentRaw, err := ctx.GetStub().GetState("EVIDENCE:" + parentEvidenceID)
	if err != nil {
		return err
	}
	parentCaseID := ""
	if parentRaw != nil {
		var parentRec EvidenceRecord
		if err := json.Unmarshal(parentRaw, &parentRec); err == nil {
			parentCaseID = parentRec.CaseID
		}
	} else {
		// Backward-compatible check for legacy derivative-only entries
		parentLineageRaw, err := ctx.GetStub().GetState("LINEAGE:" + parentEvidenceID)
		if err != nil {
			return err
		}
		if parentLineageRaw == nil {
			return fmt.Errorf("parent evidence %s does not exist on ledger", parentEvidenceID)
		}
	}

	existingChild, err := ctx.GetStub().GetState("EVIDENCE:" + childEvidenceID)
	if err != nil {
		return err
	}
	if existingChild != nil {
		return fmt.Errorf("derivative evidence %s already registered on ledger", childEvidenceID)
	}
	existingLineage, err := ctx.GetStub().GetState("LINEAGE:" + childEvidenceID)
	if err != nil {
		return err
	}
	if existingLineage != nil {
		return fmt.Errorf("lineage edge for %s already exists on ledger", childEvidenceID)
	}

	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	txID := ctx.GetStub().GetTxID()

	// Persist derivative under EVIDENCE: so multi-generation derivatives (Gen 1 -> Gen 2 -> Gen 3)
	// can serve as parents and be queried via ReadEvidence.
	childRec := EvidenceRecord{
		RecordType:   "DERIVATIVE",
		EvidenceID:   childEvidenceID,
		EvidenceCode: childEvidenceID,
		CaseID:       parentCaseID,
		SHA256Hash:   childHash,
		EvidenceType: "derivative",
		Purpose:      operation,
		RegisteredBy: userID,
		Timestamp:    ts,
		TxID:         txID,
	}
	childRaw, err := json.Marshal(childRec)
	if err != nil {
		return err
	}
	if err := ctx.GetStub().PutState("EVIDENCE:"+childEvidenceID, childRaw); err != nil {
		return err
	}

	link := DerivativeLink{
		RecordType:       "LINEAGE",
		ParentEvidenceID: parentEvidenceID,
		ChildEvidenceID:  childEvidenceID,
		ParentHash:       parentHash,
		ChildHash:        childHash,
		Operation:        operation,
		UserID:           userID,
		Timestamp:        ts,
		TxID:             txID,
	}
	raw, err := json.Marshal(link)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState("LINEAGE:"+childEvidenceID, raw)
}

func (c *EvidenceTraceContract) RecordCustodyTransfer(
	ctx contractapi.TransactionContextInterface,
	eventID, evidenceID, senderID, receiverID, location, purpose string,
) error {
	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	ev := CustodyLedgerEvent{
		RecordType: "CUSTODY",
		EventID:    eventID,
		EvidenceID: evidenceID,
		SenderID:   senderID,
		ReceiverID: receiverID,
		Location:   location,
		Purpose:    purpose,
		Status:     "PENDING",
		Timestamp:  ts,
		TxID:       ctx.GetStub().GetTxID(),
	}
	raw, err := json.Marshal(ev)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState("CUSTODY:"+eventID, raw)
}

func (c *EvidenceTraceContract) AcknowledgeCustodyTransfer(
	ctx contractapi.TransactionContextInterface,
	eventID, decision string,
) error {
	key := "CUSTODY:" + eventID
	raw, err := ctx.GetStub().GetState(key)
	if err != nil {
		return err
	}
	if raw == nil {
		return fmt.Errorf("custody event %s not found", eventID)
	}
	var ev CustodyLedgerEvent
	if err := json.Unmarshal(raw, &ev); err != nil {
		return err
	}
	if ev.Status != "PENDING" {
		return fmt.Errorf("custody event %s already finalized", eventID)
	}
	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	ev.Status = decision
	ev.Timestamp = ts
	ev.TxID = ctx.GetStub().GetTxID()
	updated, err := json.Marshal(ev)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState(key, updated)
}

func (c *EvidenceTraceContract) RecordAccessAudit(
	ctx contractapi.TransactionContextInterface,
	auditID, evidenceID, userID, action, metadata string,
) error {
	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	rec := AuditLedgerEvent{
		RecordType: "AUDIT",
		AuditID:    auditID,
		EvidenceID: evidenceID,
		UserID:     userID,
		Action:     action,
		Metadata:   metadata,
		Timestamp:  ts,
		TxID:       ctx.GetStub().GetTxID(),
	}
	raw, err := json.Marshal(rec)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState("AUDIT:"+auditID, raw)
}

func (c *EvidenceTraceContract) RecordVerification(
	ctx contractapi.TransactionContextInterface,
	verificationID, evidenceID, computedHash, registeredHash, result, verifiedBy string,
) error {
	ts, err := c.getTxTimestamp(ctx)
	if err != nil {
		return err
	}
	rec := VerificationLedgerEvent{
		RecordType:     "VERIFICATION",
		VerificationID: verificationID,
		EvidenceID:     evidenceID,
		ComputedHash:   computedHash,
		RegisteredHash: registeredHash,
		Result:         result,
		VerifiedBy:     verifiedBy,
		Timestamp:      ts,
		TxID:           ctx.GetStub().GetTxID(),
	}
	raw, err := json.Marshal(rec)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState("VERIFY:"+verificationID, raw)
}

func (c *EvidenceTraceContract) ReadEvidence(ctx contractapi.TransactionContextInterface, evidenceID string) (*EvidenceRecord, error) {
	raw, err := ctx.GetStub().GetState("EVIDENCE:" + evidenceID)
	if err != nil {
		return nil, err
	}
	if raw == nil {
		return nil, fmt.Errorf("evidence %s not found", evidenceID)
	}
	var rec EvidenceRecord
	if err := json.Unmarshal(raw, &rec); err != nil {
		return nil, err
	}
	return &rec, nil
}
