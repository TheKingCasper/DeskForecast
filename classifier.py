import joblib
from pathlib import Path
import string

#################################################

#this is the AI model, do not change this as this is what has been learned by the model
model = joblib.load(Path(__file__).with_name("ticket_classifier.joblib"))

##################################################
    




#can be used if you want to implement not enough information

def normalize_text(text):
    return " ".join(
        text.lower().translate(
            str.maketrans("", "", string.punctuation)
        ).split()
    )

def load_vague_phrases():
        file_path = Path(__file__).with_name("vague_phrases.txt")
        #read from the file oh vague phrases
        with open(file_path, "r", encoding="utf-8") as file:
            return {
                normalize_text(line)
                for line in file
                if line.strip()
            }

#open the file and read it
vague_phrases = load_vague_phrases()

#checks the user input for vague phrases
def check_description(description):
    description = normalize_text(description)


    if not description:
        return "Please add more details to ticket"

    if description in vague_phrases:
        return "Please add more details to ticket"

    return "AI Ready." #will not print to the screen, used for return data


def prediction_model(userinput):

    #to make sure the user added enough details
    status = check_description(userinput)
    
    if status == "Please add more details to ticket":
       return None

    ###########################
    
    #This is your prediction, output will be the category! dont change
    prediction = model.predict([userinput])

    #This is the confidence score if we want to display it! dont change
    confidence = model.predict_proba([userinput])[0].max()
    
    ############################
    
    
    #all output
    return prediction[0], round(float(confidence), 2)


    # ignore the below for now as the model is not ready for confidence scores yet
    # if confidence >= .70:
    #     print(">>Ticket Assigned a Category")
    # else:
    #     print(">>Technician Review Required")
        

#USE THIS TO test user input
#replace the words with whatever input from flask or sql etc...
#prediction_model("I cant log into my account")

if __name__ == "__main__":
    print(prediction_model("I cant log into my account"))
