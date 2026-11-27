import subprocess
import os
import sqlite3
#import pandas
#import PyTorch
#import LangChain RAG
#import PyCharm
'''with the content gets bigger, it is essential to make it readable and easy to develop. I hears that to pose interfaces(API), functions and CLI is a standrad to judge the quality of codes.'''

Expection = ''


while(1):
	print('''\n___Hello, I am your assistent! What can I help you?___\n
 options:
 a. I wanna go to the python workspace.
 b. I wanna go to the C workspace.
 c. I wanna go to the Cpp worksapce.
 d. I wanna go to the Java workspace.
 e. Show me the class table.                                #only support table whose name is ClassTable
 f. Update the class table.                                 #waitinig for developing
 g. Show me DDLs(Otherwise, you can type the date).         #waitinig for developing
 h. Create a class table. 									#the format is not clear.
 i. Show the Expection.										# wait wait wait, every time you kill the execution you will lose your information! Use sqlite3!
 j. Edit the Expection.
 k. Show the Schedule.
 l. Edit the Schedule.
 Please type a lowercase character:
 ''')

	option = str(input())
	if option == '/' :
		break
	elif option == 'a':
		print("Execute: python3")
		#how to execute cmd?
		'''result = subprocess.run(
	        	["python3"],
	        	capture_output=True,
	        	text=True,
	        	check=True
		)
		print(result.returncode)
		print(result.stdout)
		print(result.stderr)'''

		os.system("python3 --version")

		#if succeed :
		print("\nenvironment confirmed, welcome to write down your excellent idea!")

	elif option == 'b':
		print("Excute: gcc --verison")
		os.system("gcc --version")

		#if succeed :
		print("\nenvironment confirmed, welcome to write down your excellent idea!")

	elif option == 'c':
		print("Execute: g++ --version")
		os.system("g++ --version")

		#if succeed :
		print("\nenvironment confirmed, welcome to write down your excellent idea!")

	elif option == 'd':
		print("Execute: java --version")
		os.system("java --version")

		#if succeed :
		print("\nenvironment confirmed, welcome to write down your excellent idea!")

	elif option == 'e' :
		#use module os and sqlite3 to read the text and return the information.
		connect = sqlite3.connect("ClassTable.db")
		TableCursor = connect.cursor()
		res = TableCursor.execute("SELECT * FROM ClassTable")
		print(res.fetchall())
#	elif option == 'f' :
#well, I don't know how to change the content of a table. It perharps is more complex but I will give a try.

#	elif option == 'g' :
#the main idea is every DDL has a date, then the program caculate the left days, remember to transform them into days without month!

	elif option == 'h' :
		connect = sqlite3.connect("ClassTable.db")
		TableCursor = connect.cursor()
		name = str(input("type the name of the table:"))
		TableCursor.execute('CREATE TABLE %s("Day of the week", one, two, three, four, night)' %(name))
		#input the classes
		while(input("Whether add new days?(Y/n)")=="Y") :
			Dayoftheweek = str(input("What is the day of the week?"))
			TableCursor.execute('''
				INSERT INTO %s VALUES
				('%s', '%s', '%s', '%s', '%s', '%s')
			'''%(name,Dayoftheweek,input("the first class:"),input("the second class:"),input("the third class:"),input("the forth class:"),input("the night class:"))
			)
		connect.commit()
	elif option == 'i':
		print(f"Below is your expection:\n{Expection}")
	elif option == 'j':
		Expection = input("Type your expection:\n")
		
	elif option == 'k':
		print(f"Below is your expection:\n{Schedule}")
	elif option == 'l':
		Expection = input("Type your expection:\n")
			