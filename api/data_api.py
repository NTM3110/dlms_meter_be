import os
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from datetime import date
from app.db import get_db
from service.data_service import get_periodic_profile_data, get_instantaneous_data, get_csv_filename

router = APIRouter(tags=["data"])

@router.get("/data/profile")
def read_profile(
    outstation: str = Query(..., alias="measurement_point", description="The outstation configured for the meter"),
    target_date: date = Query(..., description="The date to fetch the profile data for"),
    export_csv: bool = Query(False, description="Whether to export the profile data as a CSV file to download"),
    db: Session = Depends(get_db)
):
    try:
        result = get_periodic_profile_data(db, target_date, outstation)
        if export_csv:
            filepath = get_csv_filename(target_date, outstation)
            if os.path.exists(filepath):
                return FileResponse(filepath, media_type="text/csv", filename=os.path.basename(filepath))
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/data/instantaneous")
def read_instantaneous(
    outstation: str = Query(..., alias="measurement_point", description="The outstation configured for the meter"),
    db: Session = Depends(get_db)
):
    try:
        result = get_instantaneous_data(db, outstation)
        return {"data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
