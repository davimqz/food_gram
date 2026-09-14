from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Restaurant
from app.schemas.restaurant import RestaurantCreate, RestaurantRead, RestaurantUpdate

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


@router.post("", response_model=RestaurantRead, status_code=status.HTTP_201_CREATED)
async def create_restaurant(
    payload: RestaurantCreate, session: AsyncSession = Depends(get_session)
) -> Restaurant:
    restaurant = Restaurant(**payload.model_dump())
    session.add(restaurant)
    await session.commit()
    await session.refresh(restaurant)
    return restaurant


@router.get("", response_model=list[RestaurantRead])
async def list_restaurants(
    cuisine: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> list[Restaurant]:
    stmt = select(Restaurant).order_by(Restaurant.id).limit(limit).offset(offset)
    if cuisine is not None:
        stmt = stmt.where(Restaurant.cuisine == cuisine)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{restaurant_id}", response_model=RestaurantRead)
async def get_restaurant(
    restaurant_id: int, session: AsyncSession = Depends(get_session)
) -> Restaurant:
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="restaurante nao encontrado"
        )
    return restaurant


@router.patch("/{restaurant_id}", response_model=RestaurantRead)
async def update_restaurant(
    restaurant_id: int,
    payload: RestaurantUpdate,
    session: AsyncSession = Depends(get_session),
) -> Restaurant:
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="restaurante nao encontrado"
        )
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(restaurant, field, value)
    await session.commit()
    await session.refresh(restaurant)
    return restaurant


@router.delete("/{restaurant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_restaurant(
    restaurant_id: int, session: AsyncSession = Depends(get_session)
) -> None:
    restaurant = await session.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="restaurante nao encontrado"
        )
    await session.delete(restaurant)
    await session.commit()
