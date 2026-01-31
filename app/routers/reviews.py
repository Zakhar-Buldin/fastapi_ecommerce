from fastapi import APIRouter, HTTPException, status
from fastapi.params import Depends
from sqlalchemy import select, update
from app.schemas import Review as ReviewSchema, ReviewCreate
from app.models.products import Product as ProductModel
from app.models.users import User as UserModel
from app.models.reviews import Review as ReviewModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.db_depends import get_async_db
from app.auth import get_current_buyer, get_current_user
from app.services.review_service import update_product_rating # Функция пересчёта рейгинта в отдельном файле

# Создаём маршрутизатор для отзывов
router = APIRouter(
    prefix="/reviews",
    tags=["reviews"],
)

@router.get("/", response_model=list[ReviewSchema])
async def get_all_reviews(db: AsyncSession = Depends(get_async_db)):
    reviews = await db.scalars(select(ReviewModel).join(ProductModel).join(UserModel).where(
                             ReviewModel.is_active == True,
                                         ProductModel.is_active == True))
    return reviews.all()



@router.get("/products/{product_id}", response_model=list[ReviewSchema], status_code=status.HTTP_200_OK)
async def get_reviews_by_product(product_id: int, db: AsyncSession = Depends(get_async_db)):
    product = await db.scalars(select(ProductModel).where(ProductModel.id == product_id,
                                                          ProductModel.is_active == True))
    if product.first() is None:
        raise HTTPException(status_code=404, detail="Product not found or inactive")

    reviews = await db.scalars(select(ReviewModel).where(ReviewModel.product_id == product_id,
                                                         ReviewModel.is_active == True))
    return reviews.all()

@router.post("/", response_model=ReviewSchema, status_code=status.HTTP_201_CREATED)
async def create_review(
        review: ReviewCreate,
        db: AsyncSession = Depends(get_async_db),
        current_user: UserModel = Depends(get_current_buyer)
):
    product_result = await db.scalars(select(ProductModel).where(ProductModel.id == review.product_id,
                                                                 ProductModel.is_active == True))
    if product_result.first() is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Product not found or inactive")

    # Проверка: оставлял ли ранее пользователь отзыв о данном товаре?
    quan_comment = await db.scalars(select(ReviewModel). where(ReviewModel.product_id == review.product_id,
                                                               ReviewModel.user_id == current_user.id))
    if quan_comment.first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The user can leave only one review for the product")

    db_review = ReviewModel(**review.model_dump(), user_id=current_user.id)
    db.add(db_review)
    await db.flush()
    await update_product_rating(db, db_review.product_id) # Пересчёт рейтинга товара после добавления отзыва
    await db.commit()
    await db.refresh(db_review)
    return db_review

@router.delete("/reviews/{review_id}")
async def delete_review(review_id: int,
                        db: AsyncSession = Depends(get_async_db),
                        current_user: UserModel = Depends(get_current_user)

):
    review_find = await db.scalars(select(ReviewModel).where(ReviewModel.id == review_id,
                                                        ReviewModel.is_active == True))
    review = review_find.first()
    if review is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found or inactive")

    if (current_user.id != review.user_id) and (current_user.role != "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="The user is neither the review creator nor the admin")

    await db.execute(
        update(ReviewModel).where(ReviewModel.id == review_id).values(is_active=False)
    )
    await db.flush()
    await update_product_rating(db=db, product_id=review.product_id) # Пересчёт рейтинга товара после удаления отзыва
    await db.commit()
    return {"message": "Review deleted"}

