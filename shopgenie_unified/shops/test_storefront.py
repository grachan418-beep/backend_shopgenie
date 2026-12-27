from uuid import uuid4
from datetime import timedelta
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import CustomUser, Shop
from customer_activity.authentication import customer_session
from products.models import Product
from .models import Offer, ShopReview


class StorefrontTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def account(label, role):
            return CustomUser.objects.create(username=label, email=label+"@example.invalid", role=role,
                                             is_email_verified=True, supabase_user_id=uuid4())
        cls.owner = account("owner","SHOP_OWNER")
        cls.other = account("other","SHOP_OWNER")
        cls.customer = account("customer","CUSTOMER")
        cls.admin = account("admin","DEVELOPER")
        cls.shop = Shop.objects.create(owner=cls.owner,name="First Shop",status="PUBLISHED")
        cls.second = Shop.objects.create(owner=cls.other,name="Other Shop",status="PUBLISHED")

    def setUp(self):
        self.api = APIClient()
        self.url = f"/api/shops/{self.shop.pk}/"
        self.mine = self.url+"my-review/"

    def google(self, user):
        self.api.credentials(HTTP_AUTHORIZATION="Customer "+customer_session(user))

    def test_public_empty_and_privacy(self):
        data = self.api.get(self.url+"storefront/").json()
        self.assertIsNone(data["average_rating"])
        self.assertEqual(data["review_count"], 0)
        self.assertNotIn("phone", data)
        self.shop.status = "SUSPENDED"
        self.shop.save()
        self.assertEqual(self.api.get(self.url+"storefront/").status_code,404)

    def test_stage_and_decide(self):
        self.api.force_authenticate(self.owner)
        result = self.api.patch("/api/shops/my_shop/", {"name":"Updated Store","description":"New description"})
        self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(result.data["name"],"First Shop")
        self.assertEqual(result.data["description"],"New description")
        change = self.shop.change_requests.get()
        url = f"/api/shops/moderation/changes/{change.pk}/"
        self.assertEqual(self.api.post(url,{"action":"approve","reason":"Reviewed"}).status_code,403)
        self.api.force_authenticate(self.admin)
        self.assertEqual(self.api.post(url,{"action":"approve","reason":"Reviewed"}).status_code,204)
        self.shop.refresh_from_db()
        self.assertEqual(self.shop.name,"Updated Store")
        self.assertEqual(self.shop.status,"PUBLISHED")

    def test_review_session_ownership_and_distribution(self):
        self.assertEqual(self.api.put(self.mine,{"rating":5}).status_code,401)
        self.google(self.owner)
        self.assertEqual(self.api.put(self.mine,{"rating":5}).status_code,403)
        self.google(self.customer)
        self.assertEqual(self.api.put(self.mine,{"rating":6}).status_code,400)
        self.assertEqual(self.api.put(self.mine,{"rating":3}).status_code,200)
        self.assertEqual(self.api.put(self.mine,{"rating":4}).status_code,200)
        self.assertEqual(self.api.get(self.url+"storefront/").data["distribution"]["4"],1)
        self.google(self.other)
        self.api.delete(self.mine)
        self.assertEqual(ShopReview.objects.count(),1)

    def test_reply_and_moderate(self):
        self.google(self.customer)
        pk = self.api.put(self.mine,{"rating":1,"comment":"Feedback"}).data["id"]
        url = f"/api/shops/my_shop/reviews/{pk}/reply/"
        self.api.force_authenticate(self.other)
        self.assertEqual(self.api.put(url,{"body":"Reply"}).status_code,404)
        self.api.force_authenticate(self.owner)
        self.assertEqual(self.api.put(url,{"body":"Reply"}).status_code,200)
        self.assertEqual(self.api.get(self.url+"reviews/").data[0]["reply"]["body"],"Reply")
        self.api.post(f"/api/shops/my_shop/feedback/review/{pk}/report/",{"reason":"Please review"})
        self.api.force_authenticate(self.admin)
        report = self.api.get("/api/shops/moderation/").data["reports"][0]
        endpoint = f"/api/shops/moderation/reports/{report['id']}/"
        for action, count in [("hide",0),("restore",1)]:
            self.assertEqual(self.api.post(endpoint,{"action":action,"reason":"Reviewed"}).status_code,204)
            self.assertEqual(self.api.get(self.url+"storefront/").data["review_count"], count)

    def test_offer_scope_and_draft(self):
        product = Product.objects.create(shop=self.second, name="Other", mrp=2, selling_price=1,cost_price=1)
        self.api.force_authenticate(self.owner)
        data = {"title":"Offer","discount_type":"PERCENTAGE","discount_value":"5","scope":"PRODUCT_SPECIFIC",
                "end_date":(timezone.now()+timedelta(days=1)).isoformat(),"products":[product.pk],"is_active":False}
        self.assertEqual(self.api.post("/api/offers/",data,format="json").status_code,400)
        product.shop=self.shop
        product.save()
        response=self.api.post("/api/offers/",data,format="json")
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(response.data["state"],"draft")
        self.assertFalse(Offer.objects.get().is_active)

    def test_promotions_publish_expire_disable_and_preserve_catalog(self):
        self.shop.latitude = 12
        self.shop.longitude = 77
        self.shop.show_location = True
        self.shop.save()
        product = Product.objects.create(shop=self.shop, name="Tea", mrp=12,
            selling_price=10, cost_price=5, stock_quantity=8, status="PUBLISHED")
        self.api.force_authenticate(self.owner)
        data = {"title": "Weekend promotion", "description": "Ask in store",
                "terms": "While stocks last", "is_active": True,
                "end_date": (timezone.now() + timedelta(days=1)).isoformat(),
                "scope": "PRODUCT_SPECIFIC", "products": [product.pk]}
        response = self.api.post("/api/offers/", data, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        endpoint = f"/api/offers/{response.data['id']}/"
        guest = APIClient()
        self.assertEqual(guest.get(endpoint).status_code, 200)
        self.assertEqual(self.api.patch(endpoint, {"is_active": False}).status_code, 200)
        self.assertEqual(guest.get(endpoint).status_code, 404)
        self.assertEqual(self.api.patch(endpoint, {"is_active": True}).status_code, 200)
        Offer.objects.update(start_date=timezone.now()-timedelta(days=2),
                             end_date=timezone.now()-timedelta(days=1))
        self.assertEqual(guest.get(endpoint).status_code, 404)
        self.assertEqual(self.api.delete(endpoint).status_code, 204)
        product.refresh_from_db()
        self.assertEqual((product.selling_price, product.mrp, product.stock_quantity), (10, 12, 8))

    def test_cover_upload_replacement_and_invalid_file(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from PIL import Image

        self.api.force_authenticate(self.owner)
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            endpoint = "/api/shops/my_shop/storefront/"
            urls = []
            for color in ("green", "blue"):
                stream = BytesIO()
                Image.new("RGB", (300, 300), color).save(stream, "PNG")
                result = self.api.post(endpoint, {
                    "cover_image": SimpleUploadedFile("cover.png", stream.getvalue(), "image/png")
                }, format="multipart")
                self.assertEqual(result.status_code, 200, result.content)
                urls.append(result.data["cover_image"])
            self.assertNotEqual(*urls)
            invalid = self.api.post(endpoint, {"cover_image": SimpleUploadedFile("bad.png", b"bad")}, format="multipart")
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(self.api.get(self.url+"storefront/").data["cover_image"], urls[-1])

    def test_postgres_effective_privileges(self):
        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL")
        with connection.cursor() as c:
            c.execute("select rolsuper,rolbypassrls from pg_roles where rolname=current_user")
            self.assertEqual(c.fetchone(), (False,False))
            for table in ("shops_offerproduct","shops_shopreview","shops_shopreviewresponse",
                          "shops_shopreviewreport","shops_shopstorefrontchangerequest"):
                for role in ("anon","authenticated","service_role"):
                    c.execute("""select relrowsecurity,has_table_privilege(%s,oid,'select,insert,update,delete'),
                        has_sequence_privilege(%s,pg_get_serial_sequence(%s,'id'),'usage,select,update')
                        from pg_class where oid=to_regclass(%s)""",[role,role,table,table])
                    self.assertEqual(c.fetchone(),(True,False,False))
