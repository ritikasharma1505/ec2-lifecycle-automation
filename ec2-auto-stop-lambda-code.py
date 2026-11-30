import os
import boto3

ec2 = boto3.client("ec2")
sns = boto3.client("sns")

TAG_KEY = os.environ.get("TAG_KEY", "AutoStop")
TAG_VALUE = os.environ.get("TAG_VALUE", "true")
TOPIC_ARN = os.environ.get("TOPIC_ARN")


def lambda_handler(event, context):
    try:
        # Find every running instance that carries our tag
        paginator = ec2.get_paginator("describe_instances")
        pages = paginator.paginate(
            Filters=[
                {"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]},
                {"Name": "instance-state-name", "Values": ["running"]},
            ]
        )

        instance_ids = [
            i["InstanceId"]
            for page in pages
            for r in page["Reservations"]
            for i in r["Instances"]
        ]

        if not instance_ids:
            message = f"No running instances tagged {TAG_KEY}={TAG_VALUE}. Nothing to stop."

            if TOPIC_ARN:
                sns.publish(
                    TopicArn=TOPIC_ARN,
                    Subject="EC2 Auto-Stop: No Instances Found",
                    Message=message,
                )

            print(message)
            return {"stopped": []}

        ec2.stop_instances(InstanceIds=instance_ids)
        print(f"Stopping {len(instance_ids)} instance(s): {instance_ids}")

        # Email the team through SNS
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject=f"Stopped {len(instance_ids)} dev server(s)",
                Message="ec2-auto-stop stopped these instances:\n" + "\n".join(instance_ids),
            )
            print("Notification sent to SNS")

        return {"stopped": instance_ids}

    except Exception as error:
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject="EC2 Auto-Stop: Execution Failed",
                Message=f"EC2 auto-stop failed.\nError: {str(error)}",
            )
        raise
