from invest.insider_edgar import (
    OwnershipFilingMeta,
    _summarize_by_symbol,
    parse_ownership_document,
)


SAMPLE_FORM4 = b"""<?xml version="1.0"?>
<ownershipDocument>
  <documentType>4</documentType>
  <periodOfReport>2026-06-05</periodOfReport>
  <issuer>
    <issuerCik>0000320193</issuerCik>
    <issuerName>Example Compute Inc.</issuerName>
    <issuerTradingSymbol>EXAI</issuerTradingSymbol>
  </issuer>
  <reportingOwner>
    <reportingOwnerId>
      <rptOwnerCik>0001234567</rptOwnerCik>
      <rptOwnerName>Jane Operator</rptOwnerName>
    </reportingOwnerId>
    <reportingOwnerRelationship>
      <isDirector>1</isDirector>
      <isOfficer>1</isOfficer>
      <isTenPercentOwner>0</isTenPercentOwner>
      <officerTitle>Chief Executive Officer</officerTitle>
    </reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>2026-06-04</value></transactionDate>
      <transactionCoding>
        <transactionFormType>4</transactionFormType>
        <transactionCode>P</transactionCode>
      </transactionCoding>
      <transactionAmounts>
        <transactionShares><value>10000</value></transactionShares>
        <transactionPricePerShare><value>42.50</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>25000</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
      <ownershipNature>
        <directOrIndirectOwnership><value>D</value></directOrIndirectOwnership>
      </ownershipNature>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>2026-06-05</value></transactionDate>
      <transactionCoding>
        <transactionFormType>4</transactionFormType>
        <transactionCode>S</transactionCode>
      </transactionCoding>
      <transactionAmounts>
        <transactionShares><value>500</value></transactionShares>
        <transactionPricePerShare><value>50.00</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts>
        <sharesOwnedFollowingTransaction><value>24500</value></sharesOwnedFollowingTransaction>
      </postTransactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""


def test_parse_ownership_document_ranks_open_market_purchase() -> None:
    filing = OwnershipFilingMeta(
        symbol="EXAI",
        issuer_cik="0000320193",
        accession_number="0000320193-26-000001",
        filing_date="2026-06-06",
        report_date="2026-06-05",
        form="4",
        primary_document="form4.xml",
        url="https://www.sec.gov/Archives/edgar/data/320193/example-index.html",
        document_url="https://www.sec.gov/Archives/edgar/data/320193/form4.xml",
    )

    parsed = parse_ownership_document(SAMPLE_FORM4, filing)
    transactions = sorted(parsed["transactions"], key=lambda row: row["importance_score"], reverse=True)

    assert parsed["symbol"] == "EXAI"
    assert len(transactions) == 2
    assert transactions[0]["transaction_code"] == "P"
    assert transactions[0]["direction"] == "buy"
    assert transactions[0]["dollar_value"] == 425000.0
    assert transactions[0]["reporting_owner"] == "Jane Operator"
    assert "Chief Executive Officer" in transactions[0]["owner_roles"]
    assert transactions[0]["importance_score"] > transactions[1]["importance_score"]


def test_summarize_by_symbol_nets_buys_against_sales() -> None:
    parsed = parse_ownership_document(SAMPLE_FORM4)
    rows = _summarize_by_symbol(parsed["transactions"])

    assert rows[0]["symbol"] == "EXAI"
    assert rows[0]["buy_count"] == 1
    assert rows[0]["sell_count"] == 1
    assert rows[0]["buy_value"] == 425000.0
    assert rows[0]["sell_value"] == 25000.0
    assert rows[0]["net_buy_value"] == 400000.0
