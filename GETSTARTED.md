Hey guys, the core infrastucture and authentication is all merged into production and development branches, so when you make your own branch
just pull from 'development'

Here is a checklist for getting started:

1 -> Pull latest code and switch into your branch
git fetch
git checkout {your branch}
git pull origin development

2 -> Set up your virtual environment

3 -> install the project requirements.txt:
pip install -r requirements.txt

4 -> Build your local database with sqlite
python manage.py migrate

5 -> Create your own node admin {superuser from previous lab}. This is how you can authorize 'authors'/accounts that have signed up
python manage.py createsuperuser

6 -> Test things out. {so far I just made sign up and log in as aswell as a basic home page to branch off of.}
python manage.py runserver

7 -> Learn the file structure {I made it similar to the django lab structure with serializers.py to use as well!}. Also if you find any helpful sources online then paste the link to the readme.md