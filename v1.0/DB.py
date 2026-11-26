import sqlite3
import Formate
#secion of DB 

def read_DB(Formate.pathDB, statements):
	connect = sqlite3.connect(pathDB)
	cursor = connect.cursor()
	cursor.execute(statements)#执行语句待设计


def write_DB(Formate.pathDB, content, statements):
	connect = sqlite3.connect(pathDB)
	cursor = connect.cursor()
	cursor.execute(statements)#执行语句待设计

#def create_classes_table()

#def drop_classes_table()

#def edit_classes_table()