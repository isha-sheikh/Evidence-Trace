package main

import (
	"log"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

func main() {
	contract := new(EvidenceTraceContract)
	chaincode, err := contractapi.NewChaincode(contract)
	if err != nil {
		log.Panicf("Error creating EvidenceTrace chaincode: %v", err)
	}

	if err := chaincode.Start(); err != nil {
		log.Panicf("Error starting EvidenceTrace chaincode: %v", err)
	}
}
