import os
import boto3

ec2 = boto3.client("ec2")
sns = boto3.client("sns")

TAG_KEY = os.environ.get("TAG_KEY", "AutoStop")
TAG_VALUE = os.environ.get("TAG_VALUE", "true")
TOPIC_ARN = os.environ.get("TOPIC_ARN")


def lambda_handler(event, context):
    try:
        # Find every stopped instance that carries our tag
        paginator = ec2.get_paginator("describe_instances")
        pages = paginator.paginate(
            Filters=[
                {"Name": f"tag:{TAG_KEY}", "Values": [TAG_VALUE]},
                {"Name": "instance-state-name", "Values": ["stopped"]},
            ]
        )

        instance_ids = [
            i["InstanceId"]
            for page in pages
            for r in page["Reservations"]
            for i in r["Instances"]
        ]

        if not instance_ids:
            message = f"No stopped instances tagged {TAG_KEY}={TAG_VALUE}. Nothing to start."

            if TOPIC_ARN:
                sns.publish(
                    TopicArn=TOPIC_ARN,
                    Subject="EC2 Auto-Start: No Instances Found",
                    Message=message,
                )

            print(message)
            return {"started": []}

        ec2.start_instances(InstanceIds=instance_ids)
        print(f"Starting {len(instance_ids)} instance(s): {instance_ids}")

        # Email the team through SNS
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject=f"Started {len(instance_ids)} dev server(s)",
                Message="ec2-auto-start started these instances:\n" + "\n".join(instance_ids),
            )
            print("Notification sent to SNS")

        return {"started": instance_ids}

    except Exception as error:
        if TOPIC_ARN:
            sns.publish(
                TopicArn=TOPIC_ARN,
                Subject="EC2 Auto-Start: Execution Failed",
                Message=f"EC2 auto-start failed.\nError: {str(error)}",
            )
        raise