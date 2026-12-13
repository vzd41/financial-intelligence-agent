from app.schemas import SecurityInput, InstrumentProfile, IdentityStatus, AssetType
def test_input_defaults():
    x=SecurityInput(identifier="US0378331005")
    assert x.lookback_days==7 and x.include_social
def test_profile():
    x=InstrumentProfile(identity_status=IdentityStatus.CONFIRMED,input_identifier="ABC",
      asset_type=AssetType.EQUITY,identity_confidence=.9)
    assert x.identity_confidence==.9
